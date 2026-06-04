"""main.py — FastAPI: orquesta todos los componentes de la plataforma AI."""
import hashlib
import json
import os
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI, File, HTTPException, UploadFile
from langchain_core.messages import HumanMessage
from pydantic import BaseModel
from qdrant_client.models import Distance, VectorParams

from agent_layer import build_agent_graph
from guardrails import HallucinationGuardrail, PIIGuardrail, SafetyGuardrail
from ingestion import IngestionPipeline
from observability import ObservablePlatform
from rag_engine import (
    CrossEncoderReranker,
    QdrantVectorStore,
    SentenceTransformerEmbedder,
)


# ===== Modelos de request/response =====

class QueryRequest(BaseModel):
    question: str
    user_id: str | None = None
    filters: dict | None = None


class QueryResponse(BaseModel):
    answer: str
    sources: list[dict] = []
    cached: bool = False
    guardrail_triggered: bool = False
    tokens: int = 0


# ===== Orquestador central =====

class AIPlatform:
    """Une todos los componentes: guardrails, RAG, agente y pipeline de ingesta."""

    def __init__(self, embedder, vector_store, reranker, guardrails, pipeline):
        self.embedder = embedder
        self.vector_store = vector_store
        self.reranker = reranker
        self.guardrails = guardrails
        self.pipeline = pipeline
        self.agent_graph = build_agent_graph()

    async def query(self, question: str) -> dict:
        # guardrails sobre el input
        for guard in self.guardrails:
            check = await guard.check_input(question)
            if check.get("blocked"):
                return {
                    "answer": check.get("message", "Consulta bloqueada por guardrail."),
                    "sources": [],
                    "tokens": 0,
                    "guardrail_triggered": True,
                    "cached": False,
                }

        # recuperar contexto del vector store
        query_vec = self.embedder.embed([question])[0]
        candidatos = await self.vector_store.search(query_vec, top_k=20)
        rerankeados = self.reranker.rerank(question, candidatos, top_k=5)

        # el agente clasifica la complejidad y genera la respuesta
        estado_final = await self.agent_graph.ainvoke({
            "messages": [HumanMessage(content=question)],
            "query": question,
            "rag_results": rerankeados,
            "needs_agent": False,
            "step_count": 0,
        })

        respuesta = estado_final["messages"][-1].content
        result = {
            "answer": respuesta,
            "sources": [
                {
                    "source": c["metadata"].get("source"),
                    "score": round(c.get("rerank_score", c.get("score", 0)), 4),
                }
                for c in rerankeados
            ],
            "tokens": 0,
            "guardrail_triggered": False,
            "cached": False,
        }

        # guardrails sobre el output
        for guard in self.guardrails:
            output_check = await guard.check_output(result["answer"], rerankeados)
            if output_check.get("blocked"):
                result["answer"] = output_check.get("sanitized", result["answer"])
                result["guardrail_triggered"] = True

        return result

    async def ingest_file(self, path: str, content: bytes) -> dict:
        return await self.pipeline.ingest_file(path, content)


# ===== Estado global de la aplicación =====

redis_client: aioredis.Redis | None = None
observable_platform: ObservablePlatform | None = None
CACHE_TTL_SEGUNDOS = 300  # 5 minutos


@asynccontextmanager
async def lifespan(app: FastAPI):
    global redis_client, observable_platform

    print("Inicializando plataforma AI...")

    # cargar modelo de embeddings (puede tardar unos segundos la primera vez)
    embedder = SentenceTransformerEmbedder()

    # conectar a Qdrant y asegurar que la colección existe
    qdrant_host = os.getenv("QDRANT_HOST", "localhost")
    qdrant_port = int(os.getenv("QDRANT_PORT", "6333"))
    coleccion = os.getenv("QDRANT_COLLECTION", "documentos")

    vector_store = QdrantVectorStore(
        host=qdrant_host, port=qdrant_port,
        collection=coleccion, dim=embedder.dimension,
    )
    colecciones = await vector_store.client.get_collections()
    nombres = [c.name for c in colecciones.collections]
    if coleccion not in nombres:
        await vector_store.client.create_collection(
            collection_name=coleccion,
            vectors_config=VectorParams(size=embedder.dimension, distance=Distance.COSINE),
        )
        print(f"Colección '{coleccion}' creada en Qdrant.")

    reranker = CrossEncoderReranker()
    guardrails = [PIIGuardrail(), HallucinationGuardrail(), SafetyGuardrail()]
    pipeline = IngestionPipeline(embedder, vector_store, guardrails)

    platform = AIPlatform(embedder, vector_store, reranker, guardrails, pipeline)
    observable_platform = ObservablePlatform(platform)

    # conectar a Redis
    redis_url = os.getenv("REDIS_URL", f"redis://{os.getenv('REDIS_HOST', 'localhost')}:6379")
    redis_client = aioredis.from_url(redis_url, decode_responses=True)
    await redis_client.ping()

    print("Plataforma AI lista.")
    yield

    # cierre ordenado de conexiones
    await redis_client.aclose()
    await vector_store.client.close()
    print("Conexiones cerradas.")


app = FastAPI(title="Plataforma AI Empresarial", lifespan=lifespan)


# ===== Endpoints =====

@app.get("/health")
async def health():
    try:
        await redis_client.ping()
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Redis no disponible: {e}")
    return {"status": "ok", "redis": "ok", "qdrant": "ok"}


@app.post("/query", response_model=QueryResponse)
async def query(req: QueryRequest):
    cache_key = f"query:{hashlib.md5(req.question.encode()).hexdigest()}"

    # intentar servir desde caché
    cached_raw = await redis_client.get(cache_key)
    if cached_raw:
        result = json.loads(cached_raw)
        result["cached"] = True
        return QueryResponse(**result)

    result = await observable_platform.query(req.question, user_id=req.user_id)

    # guardar en caché solo respuestas exitosas (no bloqueadas)
    if not result.get("guardrail_triggered") or result.get("answer"):
        await redis_client.setex(cache_key, CACHE_TTL_SEGUNDOS, json.dumps(result, default=str))

    return QueryResponse(**result)


@app.post("/ingest")
async def ingest(files: list[UploadFile] = File(...)):
    resultados = []
    for archivo in files:
        contenido = await archivo.read()
        try:
            resultado = await observable_platform.ingest(archivo.filename, contenido)
            resultados.append(resultado)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return {"archivos_procesados": len(resultados), "detalle": resultados}
