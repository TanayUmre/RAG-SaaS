from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

TOKEN_LIFETIME = timedelta(minutes=30)
ISSUER = "rag-assistant"
bearer = HTTPBearer(auto_error=False)


def issue_token(user_id: str, secret: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": user_id, "iss": ISSUER, "iat": now, "exp": now + TOKEN_LIFETIME},
        secret,
        algorithm="HS256",
    )


def current_user_id(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials:
        try:
            claims = jwt.decode(
                credentials.credentials,
                request.app.state.jwt_secret,
                algorithms=["HS256"],
                issuer=ISSUER,
                options={"require": ["sub", "iss", "iat", "exp"]},
            )
            return str(UUID(claims["sub"]))
        except (jwt.InvalidTokenError, ValueError):
            pass
    raise HTTPException(401, "A valid access token is required.", headers={"WWW-Authenticate": "Bearer"})


CurrentUser = Annotated[str, Depends(current_user_id)]
