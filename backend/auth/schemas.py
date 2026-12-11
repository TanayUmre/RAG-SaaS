from typing import Annotated

from pydantic import BaseModel, StringConstraints


class Credentials(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-zA-Z0-9_.-]{3,32}$")]
    password: Annotated[str, StringConstraints(min_length=8, max_length=128)]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
