"""Context compaction, persistent sessions, vector/Vertex memory, and async consolidation."""

from inkflow.memory.async_consolidator import (
    AsyncMemoryConsolidationPlugin,
    AsyncMemoryConsolidator,
    ConsolidationJob,
)
from inkflow.memory.compaction import (
    SlidingWindowCompactor,
    build_context_cache_config,
    build_events_compaction_config,
)
from inkflow.memory.memory_service import (
    PersistentVectorMemoryService,
    build_memory_service,
)
from inkflow.memory.session_store import build_session_service

__all__ = [
    "AsyncMemoryConsolidationPlugin",
    "AsyncMemoryConsolidator",
    "ConsolidationJob",
    "PersistentVectorMemoryService",
    "SlidingWindowCompactor",
    "build_context_cache_config",
    "build_events_compaction_config",
    "build_memory_service",
    "build_session_service",
]
