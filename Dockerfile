FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --user-group preclone

WORKDIR /app
COPY pyproject.toml ./
COPY src/ ./src/
COPY artefactos/oficial/procedencia.json artefactos/oficial/modelo.joblib.* ./artefactos/oficial/
RUN python -m pip install --no-cache-dir ".[api]" \
    && python -m preclone.modelo_oficial

USER preclone
ENV PORT=8080
EXPOSE 8080
CMD ["python", "-m", "preclone.api", "--publicar"]
