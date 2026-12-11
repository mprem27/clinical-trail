"""Optional local OCR for scanned pages. Embedded text remains the primary source."""
import os
import shutil

def page_ocr(raw, index):
    if os.getenv('CTI_PROTOCOL_OCR', '').lower() not in {'1', 'true'}:
        return ''
    if not shutil.which('tesseract'):
        raise ValueError('Local OCR is enabled but the Tesseract executable is unavailable.')
    try:
        import pypdfium2 as pdfium
        import pytesseract
    except ImportError as exc:
        raise ValueError('Install requirements-ocr.txt or disable local OCR.') from exc
    with pdfium.PdfDocument(raw) as document:
        page = document[index]
        width, height = page.get_size()
        scale = min(2.0, 2200 / max(width, height, 1))
        bitmap = page.render(scale=scale)
        try:
            return pytesseract.image_to_string(bitmap.to_pil(), timeout=15).strip()
        finally:
            bitmap.close()
            page.close()

