FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HOME=/hf-cache
COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv
# RV87: headless LibreOffice converts PowerPoint/Word uploads to PDF in the ingest worker.
# Liberation fonts are metric-compatible with Arial/Times New Roman/Courier New (most
# lecture slides); DejaVu covers the Vietnamese and math glyphs they lack.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libreoffice-impress libreoffice-writer \
      fonts-liberation fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY docker/torch-cpu.txt ./docker/torch-cpu.txt
# The lock resolves CUDA torch on Linux (and a CUDA wheel for Windows dev), but the
# container only needs CPU. Install the hash-pinned CPU wheel of the same torch version
# (docker/torch-cpu.txt), then every other locked package with its lock hashes;
# --no-deps keeps the set exactly the lock's.
RUN uv export --frozen --no-dev --no-emit-project -o /tmp/req.txt \
 && LOCKED=$(grep -E '^torch==' /tmp/req.txt | grep -v "sys_platform == 'win32'" | cut -d= -f3 | cut -d' ' -f1) \
 && PINNED=$(grep -E '^torch==' docker/torch-cpu.txt | cut -d= -f3 | cut -d' ' -f1) \
 && test -n "$LOCKED" && test "${PINNED}" = "${LOCKED}+cpu" \
 && awk '/^[A-Za-z0-9]/ { skip = ($0 ~ /^(torch|triton|nvidia-|cuda-)/) } !skip' /tmp/req.txt > /tmp/req-cpu.txt \
 && uv venv /app/.venv \
 && VIRTUAL_ENV=/app/.venv uv pip install --no-cache --no-deps --require-hashes \
      --index-url https://download.pytorch.org/whl/cpu -r docker/torch-cpu.txt \
 && VIRTUAL_ENV=/app/.venv uv pip install --no-cache --no-deps --require-hashes -r /tmp/req-cpu.txt \
 && VIRTUAL_ENV=/app/.venv uv pip check \
 && rm /tmp/req.txt /tmp/req-cpu.txt
ENV PATH=/app/.venv/bin:$PATH
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
