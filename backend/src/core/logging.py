"""Structured, PII-safe logging for WealthOS agents, API requests, and audit events."""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\b\d{10,15}\b")


def sanitize_log_text(text: str) -> str:
    """Redact potential email or phone patterns so sensitive client info never hits logs."""
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = _PHONE_RE.sub("[REDACTED_NUM]", text)
    return text


class StructuredFormatter(logging.Formatter):
    """Format log records as single-line structured JSON with PII redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": sanitize_log_text(record.getMessage()),
        }
        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            safe_extra = {}
            for k, v in extra_fields.items():
                if k.lower() in {"email", "phone", "ssn", "pan", "password", "secret", "api_key"}:
                    safe_extra[k] = "[REDACTED]"
                elif isinstance(v, str):
                    safe_extra[k] = sanitize_log_text(v)
                else:
                    safe_extra[k] = v
            payload["context"] = safe_extra
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def get_logger(name: str, level: str = "INFO") -> logging.Logger:
    """Return a configured structured logger."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredFormatter())
        logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False
    return logger
