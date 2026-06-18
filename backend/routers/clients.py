"""Track C — External client endpoints (Gemini, Hunyuan, CAD rendering).

All route bodies are left as stubs returning 501 Not Implemented.
Track C fills in the implementations.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/clients", tags=["clients"])
