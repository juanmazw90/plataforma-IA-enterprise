"""interfaces.py — Component interfaces for the enterprise AI platform."""
from typing import Protocol, runtime_checkable


@runtime_checkable
class Embedder(Protocol):
    """Converts text to vector embeddings."""
    def embed(self, texts: list[str]) -> list[list[float]]: ...
    @property
    def dimension(self) -> int: ...


@runtime_checkable
class VectorStore(Protocol):
    """Stores and retrieves vector embeddings."""
    async def upsert(self, chunks: list[dict]) -> int: ...
    async def search(
        self, query_vec: list[float], top_k: int, filters: dict | None = None,
    ) -> list[dict]: ...
    async def delete(self, doc_ids: list[str]) -> int: ...
    async def count(self) -> int: ...


@runtime_checkable
class Reranker(Protocol):
    """Reranks search results for relevance."""
    def rerank(self, query: str, docs: list[dict], top_k: int) -> list[dict]: ...


@runtime_checkable
class Generator(Protocol):
    """Generates answers from context."""
    async def generate(self, query: str, context: list[dict]) -> dict: ...


@runtime_checkable
class Guardrail(Protocol):
    """Validates inputs and outputs for safety."""
    async def check_input(self, text: str) -> dict: ...
    async def check_output(self, text: str, context: list[dict]) -> dict: ...
    @property
    def name(self) -> str: ...


# ADR Template (save as docs/adr/001-vector-store-selection.md):
#
# # ADR 001: Vector Store Selection
#
# ## Status: Accepted
#
# ## Context
# We need a vector store for ~500K documents. Options: pgvector, Qdrant, Pinecone.
#
# ## Decision
# Qdrant self-hosted in Docker.
#
# ## Consequences
# + Free, no vendor lock-in
# + Native gRPC, efficient filtering
# + Horizontal scaling via sharding
# - Ops overhead: we manage the infrastructure
# - Migration needed if moving to managed cloud later