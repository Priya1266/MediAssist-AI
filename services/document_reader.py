
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from services.preprocessor import preprocess_image


MAX_DOCUMENT_SIZE_BYTES = 5 * 1024 * 1024

SUPPORTED_IMAGE_FORMATS = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
}


@dataclass
class ExtractionResult:
    text: str
    method: str
    warning: str = ""


def extract_image_text(image_bytes: bytes) -> str:
    import pytesseract

    image = preprocess_image(image_bytes)
    return pytesseract.image_to_string(image).strip()


def extract_pdf_text(file_bytes: bytes) -> ExtractionResult:
    from pypdf import PdfReader
    import pypdfium2 as pdfium
    import pytesseract

    reader = PdfReader(BytesIO(file_bytes))

    if len(reader.pages) == 0:
        return ExtractionResult(
            "",
            "PDF text extraction",
            "The PDF contains no readable pages."
        )

    page_texts = []
    pages_needing_ocr = []

    for index, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        page_texts.append(text)

        if not text:
            pages_needing_ocr.append(index)

    if not pages_needing_ocr:
        combined_text = "\n\n".join(page_texts).strip()

        return ExtractionResult(
            combined_text,
            "PDF text extraction",
            "PDF text may be incomplete. Compare with the original."
        )

    pdf = pdfium.PdfDocument(BytesIO(file_bytes))

    try:
        for index in pages_needing_ocr:
            page = pdf[index]
            try:
                pil_image = page.render(scale=250 / 72).to_pil()

                image_buffer = BytesIO()
                pil_image.save(image_buffer, format="PNG")

                processed_image = preprocess_image(
                    image_buffer.getvalue()
                )

                page_texts[index] = pytesseract.image_to_string(
                    processed_image
                ).strip()
            finally:
                page.close()
    finally:
        pdf.close()

    combined_text = "\n\n".join(
        f"Page {index + 1}\n{text}"
        for index, text in enumerate(page_texts)
        if text
    ).strip()

    if not combined_text:
        return ExtractionResult(
            "",
            "PDF text extraction + Tesseract OCR",
            "No readable text was detected. Try a clearer document or manual entry."
        )

    return ExtractionResult(
        combined_text,
        "PDF text extraction + Tesseract OCR",
        "Some pages required OCR. Medicine names, numbers and dosages may be misread. Verify every field against the original."
    )


def extract_text(file_bytes: bytes, filename: str) -> ExtractionResult:
    if not isinstance(file_bytes, (bytes, bytearray)):
        return ExtractionResult(
            "",
            "Document validation",
            "Invalid document data."
        )

    file_bytes = bytes(file_bytes)
    suffix = Path(str(filename)).suffix.lower()

    if suffix not in {".pdf", ".png", ".jpg", ".jpeg"}:
        return ExtractionResult(
            "",
            "Unsupported format",
            "Upload PNG, JPG, JPEG or PDF."
        )

    if not file_bytes:
        return ExtractionResult(
            "",
            "Document validation",
            "The uploaded file is empty. Choose a valid document."
        )

    if len(file_bytes) > MAX_DOCUMENT_SIZE_BYTES:
        return ExtractionResult(
            "",
            "Document validation",
            "File size exceeds the 5 MB limit. Upload a smaller document."
        )

    if suffix == ".pdf":
        if not file_bytes.startswith(b"%PDF-"):
            return ExtractionResult(
                "",
                "PDF validation",
                "The file does not contain a valid PDF signature. Upload a valid PDF."
            )

        try:
            return extract_pdf_text(file_bytes)
        except Exception:
            return ExtractionResult(
                "",
                "PDF extraction",
                "Could not process this PDF. It may be damaged, encrypted or unsupported."
            )

    expected_format = SUPPORTED_IMAGE_FORMATS[suffix]

    try:
        from PIL import Image

        image = Image.open(BytesIO(file_bytes))

        if image.format != expected_format:
            return ExtractionResult(
                "",
                "Image validation",
                "The file content does not match its filename extension."
            )

        image.verify()

    except Exception:
        return ExtractionResult(
            "",
            "Image validation",
            "The uploaded image is invalid or corrupted. Upload a valid PNG or JPEG image."
        )

    try:
        text = extract_image_text(file_bytes)

        if not text:
            return ExtractionResult(
                "",
                "Tesseract OCR",
                "No readable text detected. Try a clearer image or manual entry."
            )

        return ExtractionResult(
            text,
            "Tesseract OCR + preprocessing",
            "OCR may misread handwriting, medicine names and numbers. Verify every field."
        )

    except Exception:
        return ExtractionResult(
            "",
            "Tesseract OCR",
            "OCR could not process this image. Check the image quality and OCR installation."
        )
