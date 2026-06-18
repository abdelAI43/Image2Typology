"""Forking track — Artifact fork/branch endpoints.

All route bodies are left as stubs.
Forking track fills in the implementations.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/fork", tags=["fork"])
