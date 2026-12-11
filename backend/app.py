import logging
import os
import sqlite3
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError

from backend.auth.accounts import AccountStore
from backend.auth.router import router as auth_router
from backend.config import UploadLimits
from backend.documents.router import router as documents_router
from backend.embeddings.gemini import PROJECT_ROOT
from backend.http import ApiMiddleware
from backend.questions.cache import AnswerCache
from backend.questions.router import router as questions_router
from backend.rate_limits import RateLimiter
from backend.retrieval.store import SQLiteStore

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv(PROJECT_ROOT / ".env")
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    jwt_secret = os.getenv("JWT_SECRET", "")
    if len(jwt_secret.encode()) < 32:
        raise RuntimeError("Set JWT_SECRET to a random secret of at least 32 bytes.")
    app.state.jwt_secret = jwt_secret
    app.state.upload_limits = UploadLimits.from_env()
    app.state.generation_model = os.getenv("GEMINI_GENERATION_MODEL", "gemini-3.5-flash-lite")
    database_url = os.getenv("DATABASE_URL")
    redis_url = os.getenv("UPSTASH_REDIS_REST_URL")
    redis_token = os.getenv("UPSTASH_REDIS_REST_TOKEN")
    if bool(redis_url) != bool(redis_token):
        raise RuntimeError("Set both UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN.")
    if redis_url and not redis_url.startswith("https://"):
        raise RuntimeError("UPSTASH_REDIS_REST_URL must use HTTPS.")
    cloud_required = os.getenv("REQUIRE_CLOUD_SERVICES", "").lower() in {"true", "1"}
    if cloud_required and not (database_url and redis_url):
        raise RuntimeError("Cloud mode requires DATABASE_URL and both Upstash settings.")

    with ExitStack() as resources:
        if database_url:
            from backend.retrieval.postgres import PostgresStore
            try:
                app.state.store = PostgresStore(database_url)
            except (SQLAlchemyError, ValueError) as error:
                logger.error("PostgreSQL startup failed. reason=%s", type(error).__name__)
                raise RuntimeError("PostgreSQL connection or schema initialization failed.") from None
            resources.callback(app.state.store.close)
            account_engine = app.state.store.engine
        else:
            path = Path(os.getenv("RAG_SQLITE_PATH", str(PROJECT_ROOT / ".data" / "rag.sqlite3")))
            app.state.store = SQLiteStore(path)
            account_engine = create_engine(URL.create("sqlite", database=str(path)), hide_parameters=True)
            resources.callback(account_engine.dispose)

        app.state.accounts = AccountStore(account_engine)
        app.state.rate_limiter = RateLimiter(account_engine)
        app.state.cache = AnswerCache(redis_url, redis_token) if redis_url and redis_token else None
        if app.state.cache:
            resources.callback(app.state.cache.close)
        logger.info("Backend ready. database=%s cache_configured=%s", account_engine.dialect.name, bool(app.state.cache))
        yield


load_dotenv(PROJECT_ROOT / ".env")
app = FastAPI(title="AI Knowledge & Document Assistant", lifespan=lifespan)
app.add_middleware(ApiMiddleware)
origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()]
if origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(questions_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    details = [{key: issue[key] for key in ("type", "loc", "msg")} for issue in error.errors()]
    return JSONResponse({"detail": details}, status_code=422)


@app.exception_handler(SQLAlchemyError)
@app.exception_handler(sqlite3.Error)
async def storage_error(request: Request, error: Exception) -> JSONResponse:
    logger.warning("Database operation failed. reason=%s", type(error).__name__)
    return JSONResponse({"detail": "Document or account storage is temporarily unavailable."}, status_code=503)


@app.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def readiness(request: Request) -> JSONResponse:
    engine = request.app.state.accounts.engine
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse({"status": "unavailable", "database": "unavailable"}, status_code=503)

    cache = request.app.state.cache
    cache_status = "disabled" if cache is None else "ok" if cache.ping() else "unavailable"
    return JSONResponse({
        "status": "degraded" if cache_status == "unavailable" else "ok",
        "database": "ok",
        "cache": cache_status,
    })
