FROM python:3.13-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/services/backend:/app/services

COPY services/backend/requirements.txt /app/services/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/services/backend/requirements.txt

COPY services/backend /app/services/backend
COPY services/mcp /app/services/mcp

CMD ["python", "-m", "mcp_server.server"]
