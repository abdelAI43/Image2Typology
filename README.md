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

```bash
cd APP/frontend
npm install        # first time only
npm run dev        # dev server at http://localhost:5173
```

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
