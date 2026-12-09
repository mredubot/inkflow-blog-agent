FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080

WORKDIR /app

# Create a non-root runtime user for hardened container execution
RUN groupadd --system inkflow && useradd --system --gid inkflow inkflow

COPY pyproject.toml README.md ./
COPY inkflow/ ./inkflow/
COPY schemas/ ./schemas/
COPY evals/ ./evals/

RUN pip install --upgrade pip && pip install ".[postgres]"

RUN mkdir -p /app/.inkflow_data && chown -R inkflow:inkflow /app
USER inkflow

EXPOSE 8080

# Launches the ADK API server exposing the InkFlow App with sessions and tracing
CMD ["sh", "-c", "adk api_server --host 0.0.0.0 --port ${PORT} ."]
