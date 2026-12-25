FROM python:3.12-slim-trixie AS build
RUN pip install --no-cache-dir uv==0.14.0
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
RUN uv sync --frozen --no-dev --extra server --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --extra server --no-editable

FROM python:3.12-slim-trixie
# The runtime installs nothing, so the package manager and its CVEs can go.
RUN pip uninstall --yes --quiet pip \
    && useradd --uid 10001 --no-create-home app && install -d -o app -g app /data
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER app
VOLUME /data
CMD ["reply-canary", "--help"]
