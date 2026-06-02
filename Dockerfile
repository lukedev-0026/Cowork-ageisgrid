# AegisGrid production image.
#
# Pure-stdlib runtime: the only build step is installing the package and the
# test runner. The default command runs the full deterministic test suite —
# the same gate CI uses — so `docker build` + `docker run` reproduces release
# validation anywhere.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md CHANGELOG.md Dockerfile .dockerignore ./
COPY aegisgrid ./aegisgrid
COPY tests ./tests
COPY docs ./docs
COPY scripts ./scripts

RUN pip install --no-cache-dir "pytest>=7.0" "ruff>=0.4" && \
    pip install --no-cache-dir .

# Default: run the full test suite (release validation).
CMD ["python", "-m", "pytest", "-q"]
