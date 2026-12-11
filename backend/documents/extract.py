from typing import BinaryIO

from pypdf import PdfReader


class PdfLimitExceeded(ValueError):
    pass


def extract_pdf_pages(
    pdf: BinaryIO, *, max_pages: int | None = None, max_text_bytes: int | None = None,
) -> list[tuple[int, str]]:
    """Return (page number, text) pairs, including pages with no text."""
    reader = PdfReader(pdf)
    if max_pages is not None and len(reader.pages) > max_pages:
        raise PdfLimitExceeded(f"PDFs can contain at most {max_pages} pages.")
    pages = []
    total_bytes = 0
    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text().strip().replace("\x00", "")
        total_bytes += len(text.encode("utf-8"))
        if max_text_bytes is not None and total_bytes > max_text_bytes:
            raise PdfLimitExceeded("The PDF contains too much extracted text.")
        pages.append((page_number, text))
    return pages
