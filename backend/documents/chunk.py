def chunk_pdf_pages(
    pages: list[tuple[int, str]], chunk_size: int = 200, overlap: int = 30
) -> list[tuple[int, str]]:
    """Split pages into overlapping word chunks with their original page numbers."""
    if chunk_size <= 0 or not 0 <= overlap < chunk_size:
        raise ValueError("Require 0 <= overlap < chunk_size.")

    chunks = []
    step = chunk_size - overlap
    for page_number, text in pages:
        words = text.split()
        for start in range(0, len(words), step):
            end = start + chunk_size
            chunks.append((page_number, " ".join(words[start:end])))
            if end >= len(words):
                break
    return chunks
