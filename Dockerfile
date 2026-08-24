FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    CANONICAL_CONTRACT_PATH=/app/team-c-api-contract/openapi.yaml

WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
COPY team-c-api-contract/openapi.yaml ./team-c-api-contract/openapi.yaml

RUN pip install --no-cache-dir ".[api,dashboard]" \
    && adduser --system --group app \
    && mkdir /data \
    && chown app:app /data

USER app

CMD ["uvicorn", "customer_intelligence.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
