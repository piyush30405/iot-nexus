# Backend image for the api, ingest, worker and migrate roles (ADR-0001). Non-root, no secrets baked in.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install --no-cache-dir uv==0.13.9
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
# The runtime never installs packages: drop the base image's pip/setuptools (and their vendored libraries,
# which carry CVEs flagged by docker scout) to shrink the attack surface.
RUN python -m pip uninstall --yes --no-cache-dir pip setuptools wheel >/dev/null 2>&1; \
    rm -rf /usr/local/lib/python3.13/site-packages/pip* /usr/local/lib/python3.13/site-packages/setuptools* \
    && useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin iotn \
    # D-25 (user-approved 2026-12-30): Debian 13 perl has unfixed critical CVEs and perl never runs here.
    # Force-removing an Essential package is unsupported by Debian; acceptable because this runtime image
    # never uses apt/dpkg. Do not add package installs after this line.
    && dpkg --purge --force-remove-essential --force-depends perl-base >/dev/null 2>&1 \
    && ! command -v perl
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001
EXPOSE 8000
ENTRYPOINT ["iotnexus"]
