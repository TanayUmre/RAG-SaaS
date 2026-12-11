import os
from dataclasses import dataclass


def positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as error:
        raise RuntimeError(f"{name} must be a positive integer.") from error
    if value < 1:
        raise RuntimeError(f"{name} must be a positive integer.")
    return value


@dataclass(frozen=True)
class UploadLimits:
    file_bytes: int
    pages: int
    text_bytes: int
    chunks: int
    documents: int

    @classmethod
    def from_env(cls) -> "UploadLimits":
        return cls(
            file_bytes=positive_int("MAX_PDF_BYTES", 5 * 1024**2),
            pages=positive_int("MAX_PDF_PAGES", 100),
            text_bytes=positive_int("MAX_PDF_TEXT_BYTES", 256_000),
            chunks=positive_int("MAX_PDF_CHUNKS", 200),
            documents=positive_int("MAX_DOCUMENTS_PER_USER", 10),
        )
