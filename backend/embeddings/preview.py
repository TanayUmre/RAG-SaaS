import argparse
import json
import sys
from pathlib import Path

from backend.documents.chunk import chunk_pdf_pages
from backend.documents.extract import extract_pdf_pages
from backend.embeddings.gemini import (
    MissingGeminiKey,
    embed_texts,
    gemini_client,
    split_for_embedding,
)


def preview_pdf(path: Path) -> None:
    with path.open("rb") as pdf:
        chunks = [
            (page, piece)
            for page, text in chunk_pdf_pages(extract_pdf_pages(pdf))
            for piece in split_for_embedding(text)
        ]
    if not chunks:
        print(f"{path}: no extractable text found.", file=sys.stderr)
        return
    with gemini_client() as client:
        vectors = embed_texts(client, [text for _, text in chunks], "RETRIEVAL_DOCUMENT")
        for chunk_number, ((page_number, _), vector) in enumerate(zip(chunks, vectors, strict=True), start=1):
            print(json.dumps({
                "pdf": str(path),
                "page": page_number,
                "chunk": chunk_number,
                "embedding": vector,
            }))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Print Gemini embeddings for one or more PDFs.")
    parser.add_argument("pdfs", nargs="+", type=Path, metavar="PDF")
    try:
        for pdf_path in parser.parse_args().pdfs:
            preview_pdf(pdf_path)
    except MissingGeminiKey as error:
        parser.exit(1, f"{error}\n")
