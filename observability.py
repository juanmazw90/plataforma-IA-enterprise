"""observability.py — End-to-end Langfuse instrumentation."""
import os
import time

from langfuse import Langfuse
from langfuse.decorators import langfuse_context, observe


# lee configuración desde env vars; en Docker estos vienen de docker-compose.yml
langfuse = Langfuse(
    host=os.getenv("LANGFUSE_HOST", "http://localhost:3000"),
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
)


class ObservablePlatform:
    """Wraps the AI platform with Langfuse observability."""

    def __init__(self, platform):
        self.platform = platform

    @observe(name="platform.query")
    async def query(self, question: str, user_id: str | None = None) -> dict:
        langfuse_context.update_current_trace(
            user_id=user_id,
            metadata={"environment": "production"},
        )

        start = time.perf_counter()
        result = await self.platform.query(question)
        latency_ms = (time.perf_counter() - start) * 1000

        langfuse_context.score_current_trace(
            name="latency_ms", value=latency_ms
        )
        langfuse_context.score_current_trace(
            name="num_sources", value=len(result.get("sources", []))
        )
        langfuse_context.score_current_trace(
            name="tokens", value=result.get("tokens", 0)
        )

        if result.get("guardrail_triggered"):
            langfuse_context.score_current_trace(
                name="guardrail_triggered", value=1.0
            )

        if result.get("cached"):
            langfuse_context.score_current_trace(
                name="cache_hit", value=1.0
            )

        return result

    @observe(name="platform.ingest")
    async def ingest(self, path: str, content: bytes) -> dict:
        result = await self.platform.ingest_file(path, content)
        langfuse_context.score_current_trace(
            name="chunks_ingested", value=result.get("chunks", 0)
        )
        return result


# Langfuse dashboards to create:
# 1. "Quality" — weekly faithfulness, relevancy scores from RAGAS
# 2. "Performance" — p50/p95/p99 latency, cache hit rate
# 3. "Safety" — guardrail trigger rate, PII detections, blocked queries
# 4. "Usage" — queries/day, tokens/day, cost estimates
# 5. "Errors" — error rate, low-confidence queries, timeouts

