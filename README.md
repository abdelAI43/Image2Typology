# APP — Thesis Prototype Web App

Chat-first web application for the thesis _"From Image to Typology"_.
A FastAPI backend wraps the V3 architectural-AI pipeline; a React/Vite
frontend provides the chat UI and 3D viewer.

## Quick start

### Backend

```bash
cd APP/backend
# (activate your conda env if needed)
python -m uvicorn main:app --reload --port 8000
# API at http://localhost:8000
# Docs at http://localhost:8000/docs
```

### Frontend

```powershell
cd APP/frontend
# One-time setup:
cp .env.example .env   # sets VITE_USE_MOCK=false to use the real backend
npm install

# After that, just:
npm run dev            # dev server at http://localhost:5173
```

> **Windows note:** PowerShell 5.1 does not support `&&` command chaining.
> Run each command on its own line as shown above.
> `cp` works in PowerShell (it is an alias for `Copy-Item`).
> Omit the `.env` copy step if you want mock mode (no backend needed).

Leave `VITE_USE_MOCK=true` (or omit `.env`) to demo the UI with canned data and no
backend. You chat; the orchestrator picks the single next pipeline tool, streams
`tool_start`/`tool_result` over SSE, and shows each artifact with
**Confirm / Regenerate / Edit / Fork** — the next step runs after you confirm. The
latest mesh / 3D model appears in the right-hand viewer.

### Tests

```bash
# from repo root (D:\IAAC\Classes\Thesis\code)
python -m pytest APP/backend/tests -q
```

## Structure

```
APP/
  backend/          FastAPI app + pipeline bridge + SQLite store
  frontend/         Vite + React + TypeScript UI
  API_CONTRACT.md   Endpoint reference for all tracks
```

## Environment variables

Copy `.env.example` to `.env` in the repo root and fill in:

```
GEMINI_API_KEY=...
DEEPSEEK_API_KEY=...
TENCENT_SECRET_ID=...
TENCENT_SECRET_KEY=...
APP_DEMO_MODE=false
```

**`APP_DEMO_MODE=true`** routes every external call through a cached/deterministic
fallback so a flaky API can never break a live demo: no DeepSeek → a deterministic
planner advances the pipeline one step per turn; no Gemini → cached placeholder
images; no Hunyuan → the bundled test mesh.
