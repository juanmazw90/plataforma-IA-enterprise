# Plataforma AI Empresarial

Pipeline de producción completo: ingesta de documentos, RAG con reranking, agentes LangGraph, guardrails (PII, alucinaciones, seguridad), observabilidad con Langfuse, y deployment Dockerizado con load testing.

---

## Arquitectura

```mermaid
flowchart TD
    A([Documentos\nPDF · Markdown · HTML]) --> B

    subgraph INGESTA ["Pipeline de Ingesta"]
        B[Parsing\nPyMuPDF · BeautifulSoup] --> C[Chunking\nRecursiveCharacterTextSplitter]
        C --> D[Guardrail PII\ndetección y sanitización]
    end

    D --> E[Embeddings\nsentence-transformers all-MiniLM-L6-v2]
    E --> F[(Qdrant\nVector Store)]

    Q([Query del usuario]) --> G

    subgraph QUERY ["Flujo de Consulta"]
        G[Guardrail INPUT\nPII · Prompt Injection] --> H[Búsqueda semántica\ntop-20 candidatos]
        H --> F
        F --> H
        H --> I[CrossEncoder Reranker\ntop-20 → top-5]
        I --> J{LangGraph Agent\nclasifica complejidad}
        J -->|simple| K[simple_rag\nrespuesta directa]
        J -->|complejo| L[agent_step\nrazonamiento multi-paso]
        K --> M[Guardrail OUTPUT\nPII · Alucinaciones · Seguridad]
        L --> M
    end

    M --> N[FastAPI\n/query · /ingest · /health]
    N --> O[(Redis Cache\nTTL 5 min)]
    N --> P([Respuesta con fuentes])

    subgraph OBS ["Observabilidad"]
        N --> R[Langfuse\nTraces · Spans · Scores]
    end

    style INGESTA fill:#1e3a5f,stroke:#4a9eff,color:#fff
    style QUERY fill:#1e3a2f,stroke:#4aff9e,color:#fff
    style OBS fill:#3a1e3a,stroke:#ff4aff,color:#fff
```

---

## Stack Tecnológico

| Capa            | Tecnología                            |
|-----------------|---------------------------------------|
| API             | FastAPI + Uvicorn                     |
| Embeddings      | sentence-transformers (local)         |
| Vector Store    | Qdrant v1.9                           |
| Reranking       | CrossEncoder (ms-marco-MiniLM-L-6-v2) |
| LLM             | OpenAI gpt-4o-mini                    |
| Agentes         | LangGraph                             |
| Cache           | Redis 7                               |
| Observabilidad  | Langfuse v2                           |
| Parsing         | PyMuPDF · BeautifulSoup               |
| Infraestructura | Docker Compose                        |
| Load Testing    | Locust                                |
| Gestión deps    | uv                                    |

---

## Setup rápido

**Prerrequisitos:** Docker, uv

```bash
# 1. clonar y entrar al directorio
git clone <repo> && cd plataforma-ia-empresarial

# 2. configurar variables de entorno
cp .env.example .env
# editar .env con tu OPENAI_API_KEY y credenciales de Langfuse

# 3. instalar dependencias locales (opcional, para desarrollo)
uv sync

# 4. levantar toda la infraestructura
docker compose up -d

# 5. verificar que la API está lista
curl http://localhost:8000/health
```

---

## Configuración

Copiar `.env.example` a `.env` y completar:

| Variable            | Descripción                              | Ejemplo                    |
|---------------------|------------------------------------------|----------------------------|
| `OPENAI_API_KEY`    | API key de OpenAI                        | `sk-...`                   |
| `QDRANT_HOST`       | Host de Qdrant                           | `localhost` / `qdrant`     |
| `REDIS_URL`         | URL de Redis                             | `redis://localhost:6379`   |
| `LANGFUSE_HOST`     | URL de Langfuse                          | `http://localhost:3000`    |
| `LANGFUSE_PUBLIC_KEY` | Clave pública de Langfuse              | `pk-lf-...`                |
| `LANGFUSE_SECRET_KEY` | Clave secreta de Langfuse              | `sk-lf-...`                |

---

## API Reference

### `POST /query`
Consulta la plataforma. Pasa por guardrails → RAG → agente → guardrails de output.

```bash
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "¿Cuáles son las políticas de seguridad?"}'
```

Respuesta:
```json
{
  "answer": "Según los documentos [1]...",
  "sources": [{"source": "manual.pdf", "score": 0.92}],
  "cached": false,
  "guardrail_triggered": false,
  "tokens": 0
}
```

### `POST /ingest`
Ingesta uno o más archivos (PDF, Markdown, HTML).

```bash
curl -X POST http://localhost:8000/ingest \
  -F "files=@manual.pdf" \
  -F "files=@politicas.md"
```

### `GET /health`
Verifica conectividad con Redis y Qdrant.

---

## Observabilidad

Langfuse UI disponible en `http://localhost:3000` después de `docker compose up`.

Dashboards recomendados a crear en Langfuse:
1. **Calidad** — faithfulness, relevancy (via RAGAS)
2. **Performance** — latencia p50/p95/p99, cache hit rate
3. **Seguridad** — tasa de activación de guardrails, detecciones de PII
4. **Uso** — queries/día, tokens/día, estimación de costos
5. **Errores** — tasa de error, queries de baja confianza

---

## Load Testing

```bash
# instalar dependencias de desarrollo
uv sync --dev

# correr prueba con 50 usuarios concurrentes, 5 usuarios/seg de rampa, 60 segundos
locust -f locustfile.py --host=http://localhost:8000 \
  --headless -u 50 -r 5 -t 60s

# interfaz web interactiva
locust -f locustfile.py --host=http://localhost:8000
# abrir http://localhost:8089
```

Mix de tráfico simulado: 40% queries simples · 40% queries complejas · 20% edge cases

**Objetivos de performance:**
- p95 < 3000ms en queries simples
- p95 < 8000ms en queries complejas (multi-step agent)
- Tasa de error < 1% bajo 50 usuarios concurrentes

---

## Architecture Decision Records

Las decisiones de arquitectura están documentadas en [`docs/adr/`](docs/adr/):

- [ADR 001 — Selección de Vector Store](docs/adr/001-vector-store.md) (Qdrant vs pgvector vs Pinecone)
- [ADR 002 — Modelo de Embeddings](docs/adr/002-embedding-model.md) (local vs API)
- [ADR 003 — Estrategia de Guardrails](docs/adr/003-guardrails-strategy.md) (doble barrera PII)

---

## Diseño y Principios

1. **Componentes desacoplados**: cada componente implementa un `Protocol` (`Embedder`, `VectorStore`, `Reranker`, `Generator`, `Guardrail`). Se puede reemplazar Qdrant por pgvector sin tocar el resto.

2. **Guardrails en ambos extremos**: la PII se filtra en la ingesta Y en cada respuesta generada.

3. **Observabilidad desde el día 1**: cada request genera un trace en Langfuse con spans por componente y scores automáticos de latencia, fuentes y tokens.

4. **Idempotencia en ingesta**: los chunk IDs se generan como hash del contenido, por lo que re-ingestar el mismo documento es seguro.
