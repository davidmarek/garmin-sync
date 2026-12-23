FROM ghcr.io/astral-sh/uv:0.14.0-python3.12-trixie-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable
ENV PATH=/app/.venv/bin:$PATH
# The Garmin client caches its access token under $HOME.
ENV HOME=/tmp
USER 1000:1000
CMD ["garmin-sync"]
