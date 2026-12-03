from io import BytesIO
from PIL import Image, ImageOps, ImageEnhance, ImageFilter

def preprocess_image(file_bytes: bytes) -> Image.Image:
    """Create a higher-contrast OCR copy; keep the original unchanged."""
    image = ImageOps.exif_transpose(Image.open(BytesIO(file_bytes))).convert("L")
    image = ImageOps.autocontrast(image)
    image = ImageEnhance.Contrast(image).enhance(1.5)
    image = image.filter(ImageFilter.MedianFilter(size=3))
    if image.width < 1600:
        scale = 1600 / image.width
        image = image.resize((1600, int(image.height * scale)), Image.Resampling.LANCZOS)
    return image
