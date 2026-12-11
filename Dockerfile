# CPU OCR in the container; Ollama runs separately on the host.
FROM python:3.11-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PAPERPILOT_DATABASE_URL=sqlite:////app/data/paperpilot.db \
    PAPERPILOT_STORAGE_DIR=/app/data/documents \
    PAPERPILOT_OLLAMA_URL=http://127.0.0.1:11434
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml README.md ./
COPY src ./src
COPY migrations ./migrations
COPY alembic.ini ./
RUN python -m pip install ."[ocr,extraction]" paddlepaddle==3.3.1 && mkdir -p /app/data
EXPOSE 8000
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn paperpilot.main:app --host 127.0.0.1 --port 8000"]
