FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    CANONICAL_CONTRACT_PATH=/app/team-c-api-contract/openapi.yaml

WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
COPY team-c-api-contract/openapi.yaml ./team-c-api-contract/openapi.yaml
# The one Streamlit config file, named explicitly -- never `COPY .streamlit ./.streamlit`.
# Streamlit reads secrets from `.streamlit/secrets.toml` in this same directory, so copying
# the directory would silently bake that file into the image the day anyone creates one.
# Without this line the Dashboard container runs on Streamlit's built-in theme defaults and
# renders differently from local, which is the production parity bug this pins shut.
COPY .streamlit/config.toml ./.streamlit/config.toml

RUN pip install --no-cache-dir ".[api,dashboard]" \
    && adduser --system --group app \
    && mkdir /data \
    && chown app:app /data

USER app

CMD ["uvicorn", "customer_intelligence.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
