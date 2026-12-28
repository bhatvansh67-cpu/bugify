FROM python:3.13-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/services/backend:/app/services

RUN apt-get update && apt-get install -y --no-install-recommends gcc libpq-dev && rm -rf /var/lib/apt/lists/*

COPY services/backend/requirements.txt /app/services/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/services/backend/requirements.txt

COPY services/backend /app/services/backend
COPY services/worker /app/services/worker

CMD ["celery", "-A", "worker.celery_app:celery_app", "worker", "--loglevel=info", "--queues=ingestion,analysis,ai"]
