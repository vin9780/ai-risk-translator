# Backend image. One image, four jobs - the command picks which:
#   API (default)   uvicorn app.main:app
#   consumer        python -m app.stream.consumer
#   simulator       python -m app.stream.producer --count 20
#   MCP server      python -m app.mcp_server --http
#   RAG ingest      python -m app.rag.ingest            (one-off)
# Built for the machine's own CPU; on an Apple Silicon Mac that's arm64, which also runs on AWS Graviton (cheaper).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models/hf \
    FASTEMBED_CACHE_PATH=/models/fastembed

WORKDIR /app

# Dependencies first, so code changes don't reinstall them (Docker layer cache).
COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake the embedding and reranker models into the image: no download at startup, works without internet.
RUN python -c "from fastembed import TextEmbedding; \
from fastembed.rerank.cross_encoder import TextCrossEncoder; \
TextEmbedding('BAAI/bge-small-en-v1.5'); TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2')"

COPY app ./app
COPY docs ./docs

# Never run as root.
RUN useradd --system --uid 10001 appuser && chown -R appuser /app /models
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

# One worker per container: startup seeding is not safe to run twice at once. Scale by running more containers.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
