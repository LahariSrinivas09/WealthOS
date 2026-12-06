"""Shared FastAPI dependencies: DB session, orchestrator singleton, optional API-key auth."""

from typing import Optional
from fastapi import Header

from backend.src.core.config import get_settings
from backend.src.core.exceptions import UnauthorizedAccessError
from backend.src.database.session import get_db
from backend.src.services.orchestrator import MultiAgentOrchestrator

_orchestrator: Optional[MultiAgentOrchestrator] = None


def get_orchestrator() -> MultiAgentOrchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = MultiAgentOrchestrator()
    return _orchestrator


def reset_orchestrator() -> MultiAgentOrchestrator:
    global _orchestrator
    _orchestrator = MultiAgentOrchestrator()
    return _orchestrator


def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    expected = get_settings().api_auth_key
    if expected and x_api_key != expected:
        raise UnauthorizedAccessError("Missing or invalid X-API-Key header")


__all__ = ["get_db", "get_orchestrator", "reset_orchestrator", "verify_api_key"]
