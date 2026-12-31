FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv
FROM python:3.13.15-slim-bookworm@sha256:2325bb286ec344af3e5898cc224b5844e2707ac6e26b1632516fd3edc84a5e26

ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 sentinel && useradd --uid 10001 --gid 10001 --no-create-home sentinel \
    && mkdir -p /artifacts && chown sentinel:sentinel /artifacts

WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --extra github --extra gemini --extra storage
ENV PATH="/app/.venv/bin:${PATH}"
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
ARG RELEASE_SOURCE_SHA=unversioned
LABEL org.opencontainers.image.revision="${RELEASE_SOURCE_SHA}"
ENV CODESENTINEL_SOURCE_REVISION="${RELEASE_SOURCE_SHA}"
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000", "--limit-concurrency", "32", "--no-access-log"]
