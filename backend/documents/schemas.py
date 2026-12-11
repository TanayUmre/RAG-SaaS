from typing import Literal

from pydantic import BaseModel


class UploadResponse(BaseModel):
    document_id: str
    filename: str
    chunks: int
    index_status: Literal["ready", "pending"]


class DocumentIndexResponse(BaseModel):
    document_id: str
    index_status: Literal["ready", "pending"]
