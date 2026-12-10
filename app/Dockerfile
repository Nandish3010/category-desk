FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 STORE=firestore
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY categorydesk ./categorydesk
COPY web ./web
RUN useradd --create-home --uid 1001 app && chown -R app /app
USER app
ENV PATH="/app/.venv/bin:$PATH"
# Cloud Run sets PORT; uvicorn[standard] brings the websockets implementation.
CMD ["sh", "-c", "exec uvicorn categorydesk.main:app --host 0.0.0.0 --port ${PORT:-8080} --ws websockets --proxy-headers --forwarded-allow-ips='*'"]
