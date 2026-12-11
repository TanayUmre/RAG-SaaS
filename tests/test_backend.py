import json
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai.errors import ClientError
from httpx2 import ReadTimeout
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend import rate_limits
from backend.app import app
from backend.documents import router as documents
from backend.embeddings.gemini import can_use_keyword_fallback, split_for_embedding
from backend.questions import router as questions
from backend.questions.cache import AnswerCache
from backend.retrieval.store import DocumentLimitReached, Passage, SQLiteStore

VECTOR = [1.0] + [0.0] * 767


def pdf(text):
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    content = DecodedStreamObject()
    content.set_data(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii"))
    page.replace_contents(content)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.fixture
def api(monkeypatch, tmp_path):
    for key in ("DATABASE_URL", "UPSTASH_REDIS_REST_URL", "UPSTASH_REDIS_REST_TOKEN", "REQUIRE_CLOUD_SERVICES"):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("JWT_SECRET", "temporary-test-signing-key-at-least-32-bytes")
    monkeypatch.setenv("RAG_SQLITE_PATH", str(tmp_path / "rag.sqlite3"))
    monkeypatch.setenv("MAX_DOCUMENTS_PER_USER", "1")
    monkeypatch.setattr(rate_limits, "time", lambda: 6000)
    with TestClient(app) as client:
        yield client


def register(api, name):
    response = api.post("/auth/register", json={"username": name, "password": "test-password"})
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def done(response):
    assert response.status_code == 200
    event, payload = response.text.strip().split("\n\n")[-1].split("\n", 1)
    assert event == "event: done", response.text
    return json.loads(payload.removeprefix("data: "))


def use_gemini(monkeypatch, *, available):
    @contextmanager
    def client():
        def embed_content(*, contents, **kwargs):
            if not available:
                raise ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}})
            return SimpleNamespace(embeddings=[SimpleNamespace(values=VECTOR) for _ in contents])

        def generate_content_stream(**kwargs):
            yield SimpleNamespace(candidates=[], text="Refunds take 37 days. [1] || Refunds take 37 days.")

        yield SimpleNamespace(models=SimpleNamespace(
            embed_content=embed_content, generate_content_stream=generate_content_stream,
        ))
    monkeypatch.setattr(documents, "gemini_client", client)
    monkeypatch.setattr(questions, "gemini_client", client)


def test_document_lifecycle_during_quota_outage(api, monkeypatch):
    use_gemini(monkeypatch, available=False)
    alice, bob = register(api, "alice"), register(api, "bob")
    files = {"file": ("policy.pdf", pdf("Refunds take 37 days."))}
    uploaded = api.post("/upload", headers=alice, files=files)
    assert uploaded.status_code == 201, uploaded.text
    document = uploaded.json()
    assert document["index_status"] == "pending"
    assert api.get("/documents", headers=alice).json() == [document]
    assert api.get("/documents", headers=bob).json() == []
    assert api.post("/upload", headers=alice, files=files).status_code == 409

    request = {"question": "How long are refunds?"}
    fallback = done(api.post("/ask", headers=alice, json=request))
    assert fallback["fallback_reason"] == "gemini_rate_limit"
    assert fallback["citations"][0]["page"] == 1
    assert done(api.post("/ask", headers=bob, json=request))["citations"] == []

    path = f'/documents/{document["document_id"]}'
    assert api.delete(path, headers=bob).status_code == 404
    use_gemini(monkeypatch, available=True)
    reindexed = api.post(f"{path}/index", headers=alice)
    assert reindexed.status_code == 200 and reindexed.json()["index_status"] == "ready"
    assert done(api.post("/ask", headers=alice, json=request))["answer"] == "Refunds take 37 days. [1]"
    assert api.delete(path, headers=alice).status_code == 204
    assert api.delete(path, headers=alice).status_code == 404
    assert api.post(f"{path}/index", headers=alice).status_code == 404
    assert api.get("/documents", headers=alice).json() == []
    assert done(api.post("/ask", headers=alice, json=request))["citations"] == []
    assert api.post("/upload", headers=alice, files=files).status_code == 201


def test_auth_validation_request_limits_and_health(api):
    invalid = api.post("/auth/login", json={"username": "tester", "password": "secret!"})
    assert invalid.status_code == 422 and "secret!" not in invalid.text
    assert api.post("/auth/login", content=b"x" * 40_000).status_code == 413
    chunked = api.post("/auth/login", content=iter([b'{"password":"', b"x" * 40_000]))
    assert chunked.status_code == 413
    assert api.get("/documents").status_code == 401
    assert api.get("/health/live").status_code == 200
    assert api.get("/health/ready").json() == {"status": "ok", "database": "ok", "cache": "disabled"}
    for _ in range(5):
        assert api.post("/auth/register", json={"username": "tester", "password": "test-password"}).status_code in {201, 409}
    blocked = api.post("/auth/register", json={"username": "other", "password": "test-password"})
    assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "60"


def test_document_quota_is_atomic(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store = SQLiteStore(tmp_path / "rag.sqlite3")

    def insert(index):
        try:
            store.add("owner", [Passage(str(index), "policy.pdf", 1, "search text")], None, max_documents=1)
        except DocumentLimitReached:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(insert, range(2))) == [False, True]
    assert len(store.list_documents("owner")) == 1


def test_pdf_limits_stop_before_embedding(api):
    headers = register(api, "tester")
    text_pdf = pdf("Refunds take 37 days.")
    original = app.state.upload_limits
    app.state.upload_limits = replace(original, file_bytes=len(text_pdf) - 1)
    assert api.post("/upload", headers=headers, files={"file": ("policy.pdf", text_pdf)}).status_code == 413
    app.state.upload_limits = replace(original, text_bytes=5)
    assert api.post("/upload", headers=headers, files={"file": ("policy.pdf", text_pdf)}).status_code == 413
    assert api.get("/documents", headers=headers).json() == []


def test_cache_ping_and_fail_open(api):
    def transport(request):
        operation = json.loads(request.content)[0]
        assert request.headers["Authorization"] == "Bearer test-token"
        return httpx.Response(200, json={"result": "PONG"}) if operation == "PING" else httpx.Response(503)

    cache = AnswerCache("https://test.invalid", "test-token")
    cache.close()
    with httpx.Client(base_url="https://test.invalid", headers={"Authorization": "Bearer test-token"},
                      transport=httpx.MockTransport(transport)) as client:
        cache.client = client
        assert cache.ping()
        assert cache.get("answer") is None
        cache.set("answer", "{}")


def test_source_quote_required():
    passages = [Passage("doc", "file.pdf", 1, "Refunds take 37 days.")]
    assert list(questions.valid_lines(["Refunds arrive tomorrow. [1] || Refunds arrive tomorrow."], passages)) == []
    assert list(questions.valid_lines(["Refunds take 37 days. [1] || Refunds take 37 days."], passages))


def test_current_sdk_timeout_and_unicode_embedding_budget():
    assert can_use_keyword_fallback(ReadTimeout("test timeout"))
    text = "😀" * 1000
    chunks = list(split_for_embedding(text))
    assert "".join(chunks) == text and all(len(chunk.encode()) <= 1800 for chunk in chunks)
