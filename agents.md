# Project: AI Knowledge & Document Assistant (RAG SaaS)

## Tech Stack & Deployment Architecture
- **Backend (85% focus):** Python, FastAPI, Pydantic, SQLAlchemy, Gemini API (`google-genai` with `gemini-embedding-001` for embeddings).
- **Vector DB:** SQLite (`sqlite-vec`) locally on Day 1–2 -> Neon PostgreSQL (`pgvector`) on Day 3+. Never store raw PDF files in Postgres; extract text, embed chunks, and discard the binary.
- **Caching:** Upstash Serverless Redis.
- **Frontend (15% focus):** Minimal React, Vite, Tailwind CSS (upload PDF, delete doc, streaming chat, page citations).
- **Hosting:** Render (Dockerized FastAPI backend) + Vercel (frontend) + Neon (DB) + Upstash (Redis) + Google Gemini API (hosted models).

## 5-Day / 5-Part Roadmap (Strictly One Part Per Day)
- **Part 1 (Day 1) — Embeddings & Local Vector Search:** 15-line Python similarity demo (`gemini-embedding-001`), PDF text extraction + overlapping chunker, and storing/searching chunks locally in `sqlite-vec`.
- **Part 2 (Day 2) — Core RAG API & Citations:** FastAPI `/upload` and `/ask` endpoints with Pydantic schemas; grounded LLM prompt answering strictly from retrieved chunks with exact page citations.
- **Part 3 (Day 3) — Streaming, Caching & Neon `pgvector`:** Convert `/ask` to Server-Sent Events (SSE) streaming, add Upstash Redis caching for repeated queries, and migrate vector storage to Neon PostgreSQL (`pgvector`) with SQLAlchemy.
- **Part 4 (Day 4) — Auth, Guardrails & Minimal UI:** Add JWT authentication (per-user PDF isolation), upload size/doc-count guardrails (for Render's 512 MB RAM & Neon's 1 GB limit), and a lean React + Tailwind UI (upload, delete doc, streaming chat, citations).
- **Part 5 (Day 5) — Docker, Deploy & Polish:** Dockerize the FastAPI backend, deploy live to Render + Vercel, and write an architecture-first `README.md`.

## Strict Teaching & Coding Rules
1. **No vibe coding:** Never jump ahead to the next Part or write multiple files at once. Work strictly ONE small step or function at a time.
2. **Wait for approval:** Before editing or creating any file, briefly explain the plan and wait for me to say "go" or confirm.
3. **3-Part Format for every step:**
   - **What we are building:** Plain-English explanation (assume I am a beginner to embeddings, vector search, pgvector, and RAG).
   - **Why this approach:** The engineering reason we chose this design.
   - **Alternative & trade-off:** One other way engineers solve this in production and why we skipped it.
4. **Keep code minimal and readable:** Avoid over-engineering, unnecessary abstractions, or bloated dependencies.
5. **Interview prep:** At the end of each Part, give me 2–3 sharp backend/AI interview questions covering that Part and cumulative concepts so far.