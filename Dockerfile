# The image is the package (with its structlog runtime dependency,
# resolved from pyproject.toml) on a slim Python, running as a
# non-root user with the database on a volume.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TRUEMARK_DB=/data/truemark.db

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 10001 truemark \
    && mkdir -p /data \
    && chown truemark:truemark /data

USER truemark
VOLUME ["/data"]

# The database must exist first: `docker run ... truemark init`.
HEALTHCHECK --interval=60s --timeout=10s --retries=3 \
    CMD ["truemark", "health"]

ENTRYPOINT ["truemark"]
CMD ["--help"]
