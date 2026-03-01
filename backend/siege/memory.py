"""Supermemory wrapper for Siege shared fact store.

Container tag: siege:{run_id} — all agents in a run share one container.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)

_client = None  # supermemory.AsyncSupermemory instance


def init_memory(api_key: str) -> None:
    global _client
    if not api_key:
        logger.warning("No Supermemory API key — memory features disabled")
        return
    try:
        from supermemory import AsyncSupermemory

        _client = AsyncSupermemory(api_key=api_key)
        logger.info("Supermemory client initialized")
    except Exception as e:
        logger.error(f"Failed to initialize Supermemory: {e}")


def _tag(run_id: str) -> str:
    return f"siege:{run_id}"


async def add_fact(
    run_id: str, content: str, metadata: dict | None = None
) -> bool:
    if not _client:
        return False
    try:
        kwargs: dict[str, Any] = {
            "content": content,
            "container_tag": _tag(run_id),
        }
        if metadata:
            kwargs["metadata"] = metadata
        await _client.add(**kwargs)
        return True
    except Exception as e:
        logger.warning(f"Failed to store fact: {e}")
        return False


async def search_facts(
    run_id: str, query: str, limit: int = 10
) -> list[dict[str, Any]]:
    if not _client:
        return []
    try:
        results = await _client.search.execute(
            q=query, container_tags=[_tag(run_id)], limit=limit
        )
        items: list[dict[str, Any]] = []
        if hasattr(results, "results"):
            for r in results.results:
                content = None
                if hasattr(r, "chunks") and r.chunks:
                    content = r.chunks[0].content
                if not content and hasattr(r, "title"):
                    content = r.title
                if content:
                    entry: dict[str, Any] = {"memory": content}
                    if hasattr(r, "score"):
                        entry["score"] = r.score
                    items.append(entry)
        return items
    except Exception as e:
        logger.warning(f"Failed to search facts: {e}")
        return []


async def cleanup(run_id: str) -> bool:
    if not _client:
        return False
    try:
        await _client.documents.delete_bulk(container_tags=[_tag(run_id)])
        logger.info(f"Cleaned up Supermemory for run {run_id}")
        return True
    except Exception as e:
        logger.warning(f"Failed to cleanup Supermemory: {e}")
        return False
