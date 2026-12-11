from contextlib import contextmanager
from threading import BoundedSemaphore

from fastapi import APIRouter, HTTPException, Request, Response, status
from pwdlib import PasswordHash

from backend.auth.accounts import AccountStore
from backend.auth.schemas import Credentials, TokenResponse
from backend.auth.tokens import issue_token
from backend.rate_limits import enforce_rate_limit

router = APIRouter(prefix="/auth", tags=["auth"])
password_hasher = PasswordHash.recommended()
dummy_hash = password_hasher.hash("unused-password-for-missing-accounts")
password_slots = BoundedSemaphore(2)


@contextmanager
def password_worker():
    if not password_slots.acquire(blocking=False):
        raise HTTPException(429, "Authentication is busy. Try again shortly.", headers={"Retry-After": "2"})
    try:
        yield
    finally:
        password_slots.release()


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(credentials: Credentials, request: Request, response: Response) -> TokenResponse:
    enforce_rate_limit(request, "register", 5)
    accounts: AccountStore = request.app.state.accounts
    with password_worker():
        password_hash = password_hasher.hash(credentials.password)
    user_id = accounts.register(credentials.username.lower(), password_hash)
    if user_id is None:
        raise HTTPException(409, "Username is already registered.")
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=issue_token(user_id, request.app.state.jwt_secret))


@router.post("/login")
def login(credentials: Credentials, request: Request, response: Response) -> TokenResponse:
    enforce_rate_limit(request, "login", 10)
    accounts: AccountStore = request.app.state.accounts
    user = accounts.by_username(credentials.username.lower())
    with password_worker():
        verified = password_hasher.verify(credentials.password, user[1] if user else dummy_hash)
    if not user or not verified:
        raise HTTPException(401, "Invalid username or password.")
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=issue_token(user[0], request.app.state.jwt_secret))
