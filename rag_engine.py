
"""rag_engine.py — Complete RAG engine with Qdrant + reranking + caching."""
import hashlib
import json
import time

import redis.asyncio as redis
from openai import AsyncOpenAI
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams, Filter, FieldCondition, MatchValue
from sentence_transformers import SentenceTransformer, CrossEncoder

from interfaces import Embedder, VectorStore, Reranker, Generator


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self._model = SentenceTransformer(model_name)
        self._dim = self._model.get_sentence_embedding_dimension()

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._model.encode(
            texts, batch_size=64, normalize_embeddings=True
        ).tolist()

    @property
    def dimension(self) -> int:
        return self._dim


class QdrantVectorStore:
    def __init__(self, host: str, port: int, collection: str, dim: int):
        self.client = AsyncQdrantClient(host=host, port=port)
        self.collection = collection
        self.dim = dim

    async def upsert(self, chunks: list[dict]) -> int:
        points = [
            PointStruct(
                id=c["id"],
                vector=c["embedding"],
                payload={"text": c["text"], "metadata": c["metadata"]},
            )
            for c in chunks
        ]
        await self.client.upsert(self.collection, points)
        return len(points)

    async def search(
        self, query_vec: list[float], top_k: int, filters: dict | None = None,
    ) -> list[dict]:
        qfilter = None
        if filters:
            conditions = [
                FieldCondition(key=f"metadata.{k}", match=MatchValue(value=v))
                for k, v in filters.items()
            ]
            qfilter = Filter(must=conditions)

        results = await self.client.search(
            collection_name=self.collection,
            query_vector=query_vec,
            limit=top_k,
            query_filter=qfilter,
        )
        return [
            {
                "text": r.payload["text"],
                "metadata": r.payload["metadata"],
                "score": r.score,
            }
            for r in results
        ]

    async def delete(self, doc_ids: list[str]) -> int:
        # delete by filter on metadata.doc_id
        for did in doc_ids:
            await self.client.delete(
                self.collection,
                points_selector=Filter(
                    must=[FieldCondition(key="metadata.doc_id", match=MatchValue(value=did))]
                ),
            )
        return len(doc_ids)

    async def count(self) -> int:
        info = await self.client.get_collection(self.collection)
        return info.points_count


class CrossEncoderReranker:
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self._model = CrossEncoder(model_name)

    def rerank(self, query: str, docs: list[dict], top_k: int) -> list[dict]:
        if not docs:
            return []
        pairs = [[query, d["text"]] for d in docs]
        scores = self._model.predict(pairs)
        for doc, score in zip(docs, scores):
            doc["rerank_score"] = float(score)
        docs.sort(key=lambda x: x["rerank_score"], reverse=True)
        return docs[:top_k]


class OpenAIGenerator:
    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.1):
        self.client = AsyncOpenAI()
        self.model = model
        self.temperature = temperature

    async def generate(self, query: str, context: list[dict]) -> dict:
        context_str = "\n\n".join(
            f"[{i+1}] (Source: {c['metadata'].get('source', 'N/A')})\n{c['text']}"
            for i, c in enumerate(context)
        )
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": (
                    "Answer using ONLY the provided context. "
                    "Cite sources with [1], [2]. "
                    "If context is insufficient, say so."
                )},
                {"role": "user", "content": f"Context:\n{context_str}\n\nQuestion: {query}"},
            ],
            temperature=self.temperature,
        )
        return {
            "answer": response.choices[0].message.content,
            "sources": [
                {"source": c["metadata"].get("source"), "score": c.get("rerank_score", c.get("score"))}
                for c in context
            ],
            "model": self.model,
            "tokens": response.usage.total_tokens if response.usage else 0,
        }