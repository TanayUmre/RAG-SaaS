import logging
from contextlib import contextmanager
from pathlib import PureWindowsPath
from threading import BoundedSemaphore
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    File,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from pypdf.errors import PdfReadError

from backend.auth.tokens import CurrentUser
from backend.config import UploadLimits
from backend.documents.chunk import chunk_pdf_pages
from backend.documents.extract import PdfLimitExceeded, extract_pdf_pages
from backend.documents.schemas import DocumentIndexResponse, UploadResponse
from backend.embeddings.gemini import (
    GEMINI_ERRORS,
    can_use_keyword_fallback,
    embed_texts,
    gemini_client,
    split_for_embedding,
)
from backend.rate_limits import enforce_rate_limit
from backend.retrieval.store import DocumentLimitReached, Passage, VectorStore

router = APIRouter()
logger = logging.getLogger(__name__)
document_slots = BoundedSemaphore(2)


@contextmanager
def document_worker():
    if not document_slots.acquire(blocking=False):
        raise HTTPException(429, "Document processing is busy. Try again shortly.", headers={"Retry-After": "2"})
    try:
        yield
    finally:
        document_slots.release()


def document_vectors(texts: list[str]) -> list[list[float]] | None:
    try:
        with document_worker(), gemini_client() as client:
            return list(embed_texts(client, texts, "RETRIEVAL_DOCUMENT"))
    except GEMINI_ERRORS as error:
        if can_use_keyword_fallback(error):
            logger.info("Document embedding deferred. reason=%s status=%s", type(error).__name__, getattr(error, "code", None))
            return None
        raise HTTPException(502, "Gemini could not embed this document.") from error


@router.post("/upload", status_code=status.HTTP_201_CREATED)
def upload_pdf(request: Request, file: Annotated[UploadFile, File()], user_id: CurrentUser) -> UploadResponse:
    enforce_rate_limit(request, "upload", 10, user_id=user_id)
    limits: UploadLimits = request.app.state.upload_limits
    store: VectorStore = request.app.state.store
    if file.size is not None and file.size > limits.file_bytes:
        raise HTTPException(413, "PDF exceeds the upload size limit.")
    if len(store.list_documents(user_id)) >= limits.documents:
        raise HTTPException(409, "Document limit reached. Delete a document before uploading another.")
    filename = PureWindowsPath((file.filename or "document.pdf").replace("\x00", "")).name[:255] or "document.pdf"
    try:
        with document_worker():
            pages = extract_pdf_pages(file.file, max_pages=limits.pages, max_text_bytes=limits.text_bytes)
    except PdfLimitExceeded as error:
        raise HTTPException(413, str(error)) from error
    except (PdfReadError, ValueError) as error:
        raise HTTPException(422, "Upload a readable, unencrypted PDF.") from error

    chunks = [
        (page, piece)
        for page, text in chunk_pdf_pages(pages)
        for piece in split_for_embedding(text)
    ]
    if not chunks:
        raise HTTPException(422, "The PDF contains no extractable text.")
    if len(chunks) > limits.chunks:
        raise HTTPException(413, "The PDF exceeds the passage limit.")

    vectors = document_vectors([text for _, text in chunks])
    document_id = str(uuid4())
    passages = [Passage(document_id, filename, page, text) for page, text in chunks]
    try:
        store.add(user_id, passages, vectors, max_documents=limits.documents)
    except DocumentLimitReached as error:
        raise HTTPException(409, "Document limit reached. Delete a document before uploading another.") from error
    return UploadResponse(
        document_id=document_id, filename=filename, chunks=len(passages),
        index_status="pending" if vectors is None else "ready",
    )


@router.get("/documents", response_model=list[UploadResponse])
def list_documents(request: Request, user_id: CurrentUser) -> list[UploadResponse]:
    store: VectorStore = request.app.state.store
    return [
        UploadResponse(
            document_id=document.document_id, filename=document.filename, chunks=document.chunks,
            index_status="ready" if document.indexed else "pending",
        )
        for document in store.list_documents(user_id)
    ]


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: UUID, request: Request, user_id: CurrentUser) -> Response:
    store: VectorStore = request.app.state.store
    if not store.delete_document(user_id, str(document_id)):
        raise HTTPException(404, "Document not found.")
    return Response(status_code=204)


@router.post("/documents/{document_id}/index")
def index_document(document_id: UUID, request: Request, user_id: CurrentUser) -> DocumentIndexResponse:
    enforce_rate_limit(request, "index", 10, user_id=user_id)
    store: VectorStore = request.app.state.store
    document_id_text = str(document_id)
    texts = store.pending_texts(user_id, document_id_text)
    if texts is None:
        raise HTTPException(404, "Document not found.")
    if texts:
        vectors = document_vectors(texts)
        if vectors is None:
            return DocumentIndexResponse(document_id=document_id_text, index_status="pending")
        if not store.index_document(user_id, document_id_text, vectors):
            raise HTTPException(404, "Document not found.")
    return DocumentIndexResponse(document_id=document_id_text, index_status="ready")
