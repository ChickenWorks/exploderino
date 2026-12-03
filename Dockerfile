# Published image: ghcr.io/chickenworks/exploderino (see README.md)
# Build: docker build -t exploderino .
# Run:   docker run --rm -u "$(id -u):$(id -g)" -v "$PWD:/work" exploderino deck.pptx

FROM python:3.15-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first, from the lockfile, so source edits don't invalidate this layer
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra ole --no-install-project
COPY README.md LICENSE NOTICE ./
COPY src ./src
RUN uv sync --frozen --no-dev --extra ole --no-editable
# CycloneDX SBOM of the Python packages installed above, shipped inside the image
RUN uv export --frozen --no-dev --extra ole --format cyclonedx1.5 --preview-features sbom-export \
        --output-file /app/sbom.cdx.json >/dev/null

FROM python:3.15-slim
ARG VERSION=dev
LABEL org.opencontainers.image.title="exploderino" \
      org.opencontainers.image.description="Explode Office, OpenDocument, EPUB and XPS documents into directories of readable XML, and implode them back." \
      org.opencontainers.image.version="$VERSION" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.source="https://github.com/ChickenWorks/exploderino" \
      org.opencontainers.image.documentation="https://github.com/ChickenWorks/exploderino/tree/main/docs"
COPY --from=build /app/.venv /app/.venv
COPY --from=build /app/sbom.cdx.json /usr/share/doc/exploderino/sbom.cdx.json
COPY --from=build /app/LICENSE /app/NOTICE /usr/share/doc/exploderino/
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
RUN useradd --create-home --uid 1000 exploderino
USER exploderino
WORKDIR /work
ENTRYPOINT ["exploderino"]
CMD ["--help"]
