"""Step 1: get the text out of a PDF or a photo of an invoice."""
from pathlib import Path

import pypdfium2 as pdfium

_ocr = None


def ocr(image):
    """Read text from a picture, then rebuild it line by line (left to right)."""
    global _ocr
    import numpy
    from rapidocr_onnxruntime import RapidOCR
    _ocr = _ocr or RapidOCR()
    found, _ = _ocr(numpy.array(image.convert("RGB"))[:, :, ::-1])
    boxes = []
    for points, text, _score in found or []:
        ys = [p[1] for p in points]
        boxes.append(((min(ys) + max(ys)) / 2, min(p[0] for p in points), max(ys) - min(ys), text))
    lines = []
    for middle, left, height, text in sorted(boxes):
        if lines and abs(middle - lines[-1][0]) < height * 0.6:   # same row
            lines[-1][1].append((left, text))
        else:
            lines.append((middle, [(left, text)]))
    return "\n".join("  ".join(t for _, t in sorted(words)) for _, words in lines)


def read(path: Path):
    """Returns (text, method)."""
    if path.suffix.lower() == ".pdf":
        pdf = pdfium.PdfDocument(str(path))
        try:
            pages = [pdf[i] for i in range(min(len(pdf), 5))]
            text = "\n".join(p.get_textpage().get_text_bounded() for p in pages)
            if len(text.strip()) > 40:
                return text.replace("\r", ""), "PDF text"
            return "\n".join(ocr(p.render(scale=2).to_pil()) for p in pages), "OCR (scanned PDF)"
        finally:
            pdf.close()
    from PIL import Image, ImageOps
    image = ImageOps.exif_transpose(Image.open(path))
    image.thumbnail((2200, 2200))
    return ocr(image), "OCR (photo)"
