from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


class AskRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    top_k: int = Field(default=5, ge=1, le=10)

class Citation(BaseModel):
    source: int
    document_id: str
    filename: str
    page: int

class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]