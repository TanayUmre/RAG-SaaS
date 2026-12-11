# Folio frontend

Folio is the React workspace for this project's FastAPI document assistant. It supports account creation and sign-in, PDF upload and deletion, indexing retries, and streamed answers with page references.

## Run locally

Start the backend from the project root with `python -m uvicorn backend.app:app --reload`. From this directory, run:

```powershell
npm ci
npm run dev
```

Vite proxies browser requests under `/api` to `http://127.0.0.1:8000`. Set `DEV_API_TARGET` in a frontend-local environment file to use a different development server.

## Deploy the frontend

Set the deployment root to `frontend` and use Vite's `dist` output from `npm run build`. Set `VITE_API_BASE_URL` to the public FastAPI HTTPS origin before building. The deployed API needs to allow the frontend origin through its existing CORS setting. Avoid putting API keys, database URLs, or signing secrets in frontend environment variables. Vite exposes `VITE_` values to the browser.

An access token lasts for the current browser tab session, subject to its server-issued expiry. The question thread lives in that tab's memory. Page references show the source filename and page because the backend discards the original PDF binary.

## Checks

```powershell
npm run lint
npm test
npm run build
```

`npm run test:browser` runs the real browser flow against the frontend and its connected API. Use a disposable backend database for this test. It creates a test account, uploads and deletes a synthetic PDF, checks streamed citations, and writes screenshots to `test-results/`. Set `FOLIO_TEST_URL` to override the default `http://127.0.0.1:5173`. Windows defaults to Microsoft Edge. For an isolated browser, run `npx playwright install chromium --only-shell` and set `PLAYWRIGHT_CHANNEL=bundled` before the test.
