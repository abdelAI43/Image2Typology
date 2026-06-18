"""Track A — Pipeline tool endpoints (extract, classify, retrieve, solve, render).

All route bodies are left as stubs returning 501 Not Implemented.
Track A fills in the implementations.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/tools", tags=["tools"])
