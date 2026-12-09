"""Asynchronous background memory consolidation to prevent UI and response blocking.

Offloads expensive session-to-memory summarization, PII scrubbing, and long-term
vector persistence onto a dedicated ``asyncio.Queue`` worker task so user turns
return immediately with zero consolidation latency.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.memory.base_memory_service import BaseMemoryService
from google.adk.plugins.base_plugin import BasePlugin

from inkflow.observability.logging import get_logger
from inkflow.observability.tracing import start_agent_span


@dataclass(frozen=True)
class ConsolidationJob:
    """Unit of background memory work queued after an agent turn finishes."""

    job_id: str
    app_name: str
    user_id: str
    session: Any
    enqueued_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )


class AsyncMemoryConsolidator:
    """Non-blocking background worker queue for ADK ``add_session_to_memory`` operations."""

    def __init__(
        self,
        *,
        memory_service: BaseMemoryService,
        max_queue_size: int = 256,
    ) -> None:
        self._memory_service = memory_service
        self._queue: asyncio.Queue[ConsolidationJob] = asyncio.Queue(maxsize=max_queue_size)
        self._worker_task: asyncio.Task[None] | None = None
        self._completed_jobs: int = 0
        self._failed_jobs: int = 0
        self._logger = get_logger("inkflow.memory.async_consolidator")

    @property
    def completed_jobs(self) -> int:
        """Number of background consolidation jobs finished successfully."""
        return self._completed_jobs

    @property
    def failed_jobs(self) -> int:
        """Number of background consolidation jobs that raised errors (isolated from UI)."""
        return self._failed_jobs

    @property
    def pending_jobs(self) -> int:
        """Current depth of the background memory consolidation queue."""
        return self._queue.qsize()

    def ensure_worker_started(self) -> None:
        """Lazily start the background asyncio consumer task on the active event loop."""
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(
                self._worker_loop(),
                name="inkflow-async-memory-consolidator",
            )

    def enqueue_session(self, session: Any) -> ConsolidationJob | None:
        """Schedule a session for non-blocking background consolidation and return immediately."""
        self.ensure_worker_started()
        job = ConsolidationJob(
            job_id=f"MEMJOB-{uuid.uuid4().hex[:8].upper()}",
            app_name=getattr(session, "app_name", "inkflow"),
            user_id=getattr(session, "user_id", "default_author"),
            session=session,
        )
        try:
            self._queue.put_nowait(job)
            self._logger.info(
                "memory_consolidation_enqueued",
                job_id=job.job_id,
                user_id=job.user_id,
                queue_depth=self._queue.qsize(),
            )
            return job
        except asyncio.QueueFull:
            self._logger.warning(
                "memory_consolidation_queue_full",
                job_id=job.job_id,
                user_id=job.user_id,
            )
            return None

    async def _worker_loop(self) -> None:
        while True:
            job = await self._queue.get()
            try:
                with start_agent_span(
                    "inkflow.memory.consolidate",
                    attributes={"inkflow.memory.job_id": job.job_id, "inkflow.user_id": job.user_id},
                ):
                    await self._memory_service.add_session_to_memory(job.session)
                self._completed_jobs += 1
                self._logger.info(
                    "memory_consolidation_completed",
                    job_id=job.job_id,
                    user_id=job.user_id,
                    total_completed=self._completed_jobs,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._failed_jobs += 1
                self._logger.error(
                    "memory_consolidation_failed",
                    job_id=job.job_id,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                )
            finally:
                self._queue.task_done()

    async def drain(self, timeout_seconds: float = 5.0) -> None:
        """Wait for all queued background consolidation jobs to finish."""
        await asyncio.wait_for(self._queue.join(), timeout=timeout_seconds)

    async def shutdown(self, drain_timeout_seconds: float = 5.0) -> None:
        """Gracefully drain pending memory jobs and stop the background worker task."""
        if self._worker_task is None:
            return
        try:
            await self.drain(timeout_seconds=drain_timeout_seconds)
        except TimeoutError:
            self._logger.warning("memory_consolidation_drain_timeout")
        self._worker_task.cancel()
        try:
            await self._worker_task
        except asyncio.CancelledError:
            pass
        self._worker_task = None


class AsyncMemoryConsolidationPlugin(BasePlugin):
    """ADK Plugin that fires non-blocking background memory consolidation after root turns."""

    def __init__(
        self,
        *,
        consolidator: AsyncMemoryConsolidator | None = None,
        root_agent_name: str = "inkflow_coordinator",
    ) -> None:
        super().__init__(name="inkflow_async_memory_consolidation")
        self._consolidator = consolidator
        self._root_agent_name = root_agent_name
        self._logger = get_logger("inkflow.memory.plugin")

    def attach_consolidator(self, consolidator: AsyncMemoryConsolidator) -> None:
        """Attach a runtime ``AsyncMemoryConsolidator`` initialized by the Runner."""
        self._consolidator = consolidator

    async def after_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> Any:
        """Trigger non-blocking session-to-memory consolidation when the root agent completes."""
        if getattr(agent, "name", None) != self._root_agent_name:
            return None

        session = getattr(callback_context, "_invocation_context", None)
        session_obj = getattr(session, "session", None) if session is not None else None
        if session_obj is None:
            session_obj = getattr(callback_context, "session", None)
        if session_obj is None:
            return None

        if self._consolidator is not None:
            self._consolidator.enqueue_session(session_obj)
            return None

        # Fallback: invoke Runner-attached memory_service in a background asyncio task
        inv_ctx = getattr(callback_context, "_invocation_context", None)
        memory_service = getattr(inv_ctx, "memory_service", None) if inv_ctx is not None else None
        if memory_service is not None:
            task = asyncio.create_task(
                memory_service.add_session_to_memory(session_obj),
                name="inkflow-memory-background-sync",
            )
            task.add_done_callback(self._log_background_task_result)
        return None

    def _log_background_task_result(self, task: asyncio.Task[Any]) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            self._logger.error(
                "memory_background_task_failed",
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
