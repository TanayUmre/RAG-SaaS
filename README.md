# AI Knowledge and Document Assistant

FastAPI extracts text from uploaded PDFs, splits it into page-aware passages, and stores text with per-user ownership. Gemini creates embeddings and answers questions from retrieved passages. The API streams answers and page citations over Server-Sent Events. When Gemini is unavailable, the database can still return cited excerpts.

## Architecture

- **Local development** uses SQLite with sqlite-vec for vectors and FTS5 for keyword search.
- **Hosted storage** uses Neon PostgreSQL with pgvector and PostgreSQL full-text search. On startup, the backend creates its tables and runs the first recorded passage migration inside a transaction.
- **Caching** uses Upstash Redis for completed answers. Cache keys include the user and the selected passages. Cache faults fall back to fresh generation. Cached answers expire after 15 minutes.
- **Accounts** use Argon2 password hashes and 30-minute JWT access tokens. The backend scopes every document operation to the signed-in user. Raw PDF binaries are discarded after processing.

## Local setup

Use Python 3.13, create a virtual environment, and install the backend requirements:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt
```

For a fresh setup, copy `.env.example` to `.env` and generate a signing secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Set `JWT_SECRET` and `GEMINI_API_KEY`. Use the existing `.env` when one is already present.

Set `DATABASE_URL` to use Neon, with TLS enabled. Set both `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` to enable caching. Local use can omit those three settings. Setting `REQUIRE_CLOUD_SERVICES=true` prevents the hosted app from falling back to local disk or silently starting with missing cache credentials.

```powershell
.venv\Scripts\python -m uvicorn backend.app:app --reload
.venv\Scripts\python -m pip install -r backend/requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check backend tests
.venv\Scripts\python -m mypy --cache-dir "$env:TEMP/rag-mypy" --explicit-package-bases --ignore-missing-imports --check-untyped-defs backend
```

The API is documented at `/docs`. `/health/live` confirms the process is serving. `/health/ready` checks the database and sends `PING` to Upstash when configured. It returns HTTP 503 when the database is unavailable. A cache outage reports a degraded status while the API continues serving.

## API

| Endpoint | Behavior |
| --- | --- |
| `POST /auth/register`, `POST /auth/login` | Accept username and password as JSON and return a bearer token. |
| `POST /upload` | Accepts a multipart field named `file`. Returns the document ID, passage count, and semantic indexing status. |
| `GET /documents` | Lists documents belonging to the authenticated user. |
| `DELETE /documents/{document_id}` | Removes the owner's searchable text and vectors. Returns 404 if the document is unavailable to that user. |
| `POST /documents/{document_id}/index` | Retries embedding a PDF that was saved during an outage, using its saved passages. |
| `POST /ask` | Accepts a question and optional `top_k`. Emits `delta`, then `done` or `error`. A `reset` event tells the client to discard partial generated text before appending keyword excerpts. |

Include the bearer token on document and question requests. The final stream payload carries the answer and citations, and includes `mode: "excerpts"` for keyword results. Citations refer to PDF page positions. Generated claims require a verbatim source quote, which verifies that the quote exists in the cited passage.

PDFs default to 5 MiB, 100 pages, 256,000 extracted UTF-8 bytes, and 200 passages. Each account can store ten documents by default. The environment template lists the overrides. Authentication and model-intensive requests have per-minute limits. Image-only PDFs need OCR before upload.

Deleting a document removes it from future retrieval. Previously generated cache entries age out within 15 minutes, and requests that fetched a passage before deletion may still finish.

## Backend deployment

```powershell
docker build -t rag-saas-api .
docker run --rm --env-file .env -p 8000:8000 rag-saas-api
```

On Render, use the root Dockerfile and `/health/ready` as the health check. The optional `render.yaml` contains the service settings. Configure secrets in Render's environment settings. Use a unique production signing secret. When deploying a separate frontend, set `CORS_ORIGINS` to its public origin. Verify that the HTTPS readiness endpoint reports both database and cache as `ok`, then try registration, upload, a cited answer, and deletion. Render's free filesystem is temporary, so hosted accounts and documents belong in Neon.

Application logs show request IDs, route templates, status codes, durations, and provider failure categories. Use them to investigate failures without logging passwords, tokens, questions, or passage text. Retain backups of the database and keep credentials in a secret manager. The application runs independently of Codex.
