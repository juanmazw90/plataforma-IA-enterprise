FROM python:3.12-slim

# instalar uv desde imagen oficial
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# copiar dependencias primero para aprovechar la caché de capas de Docker
COPY pyproject.toml .

# instalar dependencias de producción en el entorno virtual
RUN uv sync --no-dev --frozen

# copiar código fuente
COPY *.py .

# agregar el entorno virtual al PATH
ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
