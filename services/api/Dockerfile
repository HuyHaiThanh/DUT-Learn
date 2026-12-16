FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HOME=/hf-cache
COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
# The lock resolves CUDA torch on Linux, but embeddings only need CPU. Install the
# CPU wheel of the same torch version and keep every other package at its locked
# version (same approach as deploy/hf-space/Dockerfile).
RUN uv export --frozen --no-dev --no-hashes --no-emit-project -o /tmp/req.txt \
 && TORCH=$(grep -E '^torch==' /tmp/req.txt | cut -d= -f3 | cut -d' ' -f1) \
 && test -n "$TORCH" \
 && grep -vE '^(torch|triton|nvidia-|cuda-)' /tmp/req.txt > /tmp/req-cpu.txt \
 && uv venv /app/.venv \
 && VIRTUAL_ENV=/app/.venv uv pip install --no-cache "torch==${TORCH}" --index-url https://download.pytorch.org/whl/cpu \
 && VIRTUAL_ENV=/app/.venv uv pip install --no-cache --no-deps -r /tmp/req-cpu.txt \
 && rm /tmp/req.txt /tmp/req-cpu.txt
ENV PATH=/app/.venv/bin:$PATH
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
