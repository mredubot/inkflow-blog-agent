"""Production async Runner factory with persistent sessions, vector/Vertex memory, and CLI."""

from __future__ import annotations

import argparse
import asyncio
import uuid
from dataclasses import dataclass
from typing import Any

from dotenv import load_dotenv
from google.adk.runners import Runner
from google.genai import types

from inkflow.agent import build_inkflow_app
from inkflow.config.settings import InkFlowSettings, get_settings
from inkflow.memory.async_consolidator import AsyncMemoryConsolidator
from inkflow.memory.memory_service import build_memory_service
from inkflow.memory.session_store import build_session_service
from inkflow.observability.logging import get_logger
from inkflow.observability.tracing import start_agent_span


@dataclass
class InkFlowRuntime:
    """Managed runtime bundle combining ADK Runner, persistent stores, and async memory worker."""

    runner: Runner
    session_service: Any
    memory_service: Any
    memory_consolidator: AsyncMemoryConsolidator
    app_name: str = "inkflow"

    async def run_turn(
        self,
        *,
        user_id: str,
        session_id: str,
        prompt: str,
    ) -> list[str]:
        """Execute a single conversational turn under a root OpenTelemetry span."""
        logger = get_logger("inkflow.runner")
        existing = await self.session_service.get_session(
            app_name=self.app_name,
            user_id=user_id,
            session_id=session_id,
        )
        if existing is None:
            await self.session_service.create_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=session_id,
            )

        message = types.Content(
            role="user",
            parts=[types.Part.from_text(text=prompt)],
        )
        responses: list[str] = []

        with start_agent_span(
            "inkflow.request",
            attributes={"inkflow.user_id": user_id, "inkflow.session_id": session_id},
        ):
            logger.info(
                "editorial_turn_started",
                user_id=user_id,
                session_id=session_id,
            )
            async for event in self.runner.run_async(
                user_id=user_id,
                session_id=session_id,
                new_message=message,
            ):
                content = getattr(event, "content", None)
                parts = getattr(content, "parts", None) if content else None
                if not parts:
                    continue
                for part in parts:
                    text = getattr(part, "text", None)
                    if text:
                        responses.append(text)

            logger.info(
                "editorial_turn_completed",
                user_id=user_id,
                session_id=session_id,
                response_chunks=len(responses),
                queued_memory_jobs=self.memory_consolidator.pending_jobs,
            )

        return responses

    async def shutdown(self) -> None:
        """Gracefully drain background async memory jobs and close local resources."""
        await self.memory_consolidator.shutdown(drain_timeout_seconds=5.0)
        close_fn = getattr(self.memory_service, "close", None)
        if callable(close_fn):
            close_fn()


def build_runtime(settings: InkFlowSettings | None = None) -> InkFlowRuntime:
    """Assemble the complete production ADK ``Runner`` with durable state & async memory."""
    cfg = settings or get_settings()
    adk_app, async_memory_plugin = build_inkflow_app(cfg)
    session_service = build_session_service(cfg)
    memory_service = build_memory_service(cfg)
    consolidator = AsyncMemoryConsolidator(memory_service=memory_service)
    async_memory_plugin.attach_consolidator(consolidator)

    runner = Runner(
        app=adk_app,
        session_service=session_service,
        memory_service=memory_service,
    )
    return InkFlowRuntime(
        runner=runner,
        session_service=session_service,
        memory_service=memory_service,
        memory_consolidator=consolidator,
        app_name=adk_app.name,
    )


async def _run_cli_prompt(prompt: str, user_id: str, session_id: str) -> None:
    logger = get_logger("inkflow.cli")
    runtime = build_runtime()
    try:
        chunks = await runtime.run_turn(
            user_id=user_id,
            session_id=session_id,
            prompt=prompt,
        )
        logger.info("cli_response_rendered", output="\n".join(chunks))
    finally:
        await runtime.shutdown()


def cli_main() -> None:
    """Command-line entrypoint for executing a single editorial workflow turn."""
    load_dotenv()
    parser = argparse.ArgumentParser(
        prog="inkflow-cli",
        description="Run the InkFlow Automated Technical Blog Publisher Agent.",
    )
    parser.add_argument(
        "--prompt",
        required=True,
        help="Editorial instruction (e.g., 'Write a technical blog post on AgentOps tracing').",
    )
    parser.add_argument("--user-id", default="editorial_author_01")
    parser.add_argument("--session-id", default=f"sess-{uuid.uuid4().hex[:8]}")
    args = parser.parse_args()
    asyncio.run(_run_cli_prompt(args.prompt, args.user_id, args.session_id))
