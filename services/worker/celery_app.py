from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure backend app is importable when worker runs independently
_BACKEND_DIR = str(Path(__file__).resolve().parents[1] / "backend")
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from celery import Celery
from kombu import Queue

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "bugify_worker",
    broker=os.getenv("CELERY_BROKER_URL", settings.celery_broker_url),
    backend=os.getenv("CELERY_RESULT_BACKEND", settings.celery_result_backend),
    include=["worker.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_queues=(
        Queue("ingestion"),
        Queue("analysis"),
        Queue("ai"),
    ),
    task_default_queue="analysis",
    task_routes={
        "worker.tasks.run_commit_analysis": {"queue": "analysis"},
        "worker.tasks.generate_ai_explanation_task": {"queue": "ai"},
        "worker.tasks.ping": {"queue": "ingestion"},
    },
)
