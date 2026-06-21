"""FastAPI application entry point.

Run with:
    python -m uvicorn main:app --reload --port 8000
from APP/backend/.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

import store
import app_config
from routers import assets, clients, cv, fork, orchestrator, tools

app = FastAPI(
    title="Thesis Pipeline API",
    description="From Image to Typology — V3 Graph RAG backend",
    version="0.1.0",
)

# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Static file serving ───────────────────────────────────────────────────────
# DATA_DIR is guaranteed to exist after init_db(); mount it immediately so the
# route is registered before any startup events fire.
app_config.DATA_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/files", StaticFiles(directory=str(app_config.DATA_DIR)), name="files")

# ── Startup ───────────────────────────────────────────────────────────────────
@app.on_event("startup")
async def startup():
    store.init_db()


# ── Health check ─────────────────────────────────────────────────────────────
@app.get("/health", tags=["meta"])
async def health():
    return {"status": "ok"}


# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(tools.router)
app.include_router(clients.router)
app.include_router(orchestrator.router)
app.include_router(fork.router)
app.include_router(cv.router)
app.include_router(assets.router)
