FROM python:3.13-slim

WORKDIR /app

# Install dependencies
RUN pip install --no-cache-dir \
    fastapi==0.115.11 \
    "uvicorn[standard]==0.34.0" \
    httpx==0.28.1 \
    pydantic==2.10.6 \
    python-dotenv==1.0.1

# Copy proxy code into /app/apps/free_llm_proxy to match python package structure
COPY . /app/apps/free_llm_proxy/

# Run as uid/gid 1000, matching the workstation user that owns the bind-mounted data
# directory. As root the container created root:root-owned SQLite files, and a host-side
# writer (the engine logs to the same database) could append to the WAL but never
# checkpoint the main file — SQLITE_READONLY at checkpoint time, with the WAL growing.
# mkdir runs before USER so a fresh named volume inherits this ownership from the image.
# Only the data directory is handed over: the code stays root-owned so a compromised
# proxy cannot rewrite its own source.
ARG APP_UID=1000
ARG APP_GID=1000
RUN groupadd --gid "$APP_GID" app \
    && useradd --uid "$APP_UID" --gid "$APP_GID" --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /app/apps/free_llm_proxy/data \
    && chown -R app:app /app/apps/free_llm_proxy/data
ENV PYTHONDONTWRITEBYTECODE=1
USER app

WORKDIR /app/apps/free_llm_proxy

EXPOSE 8086

CMD ["python", "main.py", "--host", "0.0.0.0", "--port", "8086"]
