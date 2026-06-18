"""Integration — Chat orchestrator endpoint (streaming).

All route bodies are left as stubs.
Integration track fills in the implementations.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/chat", tags=["chat"])
