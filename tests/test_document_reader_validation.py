
from io import BytesIO

from PIL import Image

from services import document_reader


def create_test_png():
    buffer = BytesIO()
    image = Image.new("RGB", (100, 100), "white")
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_rejects_empty_file():
    result = document_reader.extract_text(b"", "empty.pdf")

    assert result.text == ""
    assert "empty" in result.warning.lower()


def test_rejects_oversized_file():
    data = b"%PDF-" + b"A" * document_reader.MAX_DOCUMENT_SIZE_BYTES

    result = document_reader.extract_text(data, "large.pdf")

    assert result.text == ""
    assert "5 MB" in result.warning


def test_rejects_unsupported_extension():
    result = document_reader.extract_text(b"some data", "document.txt")

    assert result.text == ""
    assert result.method == "Unsupported format"


def test_rejects_invalid_pdf_signature():
    result = document_reader.extract_text(
        b"not a real pdf",
        "document.pdf"
    )

    assert result.text == ""
    assert "PDF signature" in result.warning


def test_rejects_invalid_image():
    result = document_reader.extract_text(
        b"not an image",
        "document.png"
    )

    assert result.text == ""
    assert "invalid or corrupted" in result.warning


def test_rejects_mismatched_image_extension():
    result = document_reader.extract_text(
        create_test_png(),
        "document.jpg"
    )

    assert result.text == ""
    assert "does not match" in result.warning


def test_valid_image_calls_ocr(monkeypatch):
    monkeypatch.setattr(
        document_reader,
        "extract_image_text",
        lambda image_bytes: "Sample prescription text"
    )

    result = document_reader.extract_text(
        create_test_png(),
        "document.png"
    )

    assert result.text == "Sample prescription text"
    assert result.method == "Tesseract OCR + preprocessing"


def test_empty_ocr_result_returns_warning(monkeypatch):
    monkeypatch.setattr(
        document_reader,
        "extract_image_text",
        lambda image_bytes: ""
    )

    result = document_reader.extract_text(
        create_test_png(),
        "document.png"
    )

    assert result.text == ""
    assert "No readable text" in result.warning


def test_corrupted_pdf_returns_safe_warning():
    result = document_reader.extract_text(
        b"%PDF-1.4\nThis is not a valid PDF document",
        "corrupted.pdf"
    )

    assert result.text == ""
    assert result.warning

from io import BytesIO
from PIL import Image
from services import document_reader


def create_blank_png():
    buffer = BytesIO()
    image = Image.new("RGB", (300, 200), "white")
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_blank_image_returns_no_readable_text(monkeypatch):
    monkeypatch.setattr(
        document_reader,
        "extract_image_text",
        lambda image_bytes: ""
    )

    result = document_reader.extract_text(
        create_blank_png(),
        "blank.png"
    )

    assert result.text == ""
    assert "No readable text" in result.warning


def test_blurry_image_with_no_ocr_text(monkeypatch):
    monkeypatch.setattr(
        document_reader,
        "extract_image_text",
        lambda image_bytes: ""
    )

    result = document_reader.extract_text(
        create_blank_png(),
        "blurry.png"
    )

    assert result.text == ""
    assert result.warning


def test_unreadable_pdf_returns_warning(monkeypatch):
    from services.document_reader import ExtractionResult

    monkeypatch.setattr(
        document_reader,
        "extract_pdf_text",
        lambda file_bytes: ExtractionResult(
            "",
            "PDF text extraction",
            "No readable text detected. Check the original document."
        )
    )

    result = document_reader.extract_text(
        b"%PDF-test",
        "unreadable.pdf"
    )

    assert result.text == ""
    assert "No readable text" in result.warning
