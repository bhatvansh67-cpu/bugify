import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any


_SAFE_EXTRA_KEYS = (
    "repository_id",
    "commit_id",
    "commit_sha",
    "analysis_id",
    "delivery_id",
    "job_status",
    "duration_ms",
    "retry_count",
    "ai_status",
    "task_name",
    "queue",
    "event",
)


class StructuredJsonFormatter(logging.Formatter):
    """Structured JSON log formatter that excludes secrets and raw repo payloads."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in _SAFE_EXTRA_KEYS:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StructuredJsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
