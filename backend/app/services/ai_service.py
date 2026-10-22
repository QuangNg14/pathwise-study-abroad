"""Streaming helper for AI responses: yields SSE-formatted strings for StreamingResponse.

SSE format per event:
  data: <json payload>\n\n
"""

import json
import logging
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.llm_client import anthropic_client

logger = logging.getLogger(__name__)


async def _stream_claude(
    prompt: str, db: AsyncSession | None = None, max_tokens: int = 2048
) -> AsyncGenerator[str, None]:
    """Wrap Claude streaming API into SSE-formatted string chunks.

    If a db session is provided, token usage is recorded in platform_usage
    after the stream completes.
    """
    client = anthropic_client()

    async with client.messages.stream(
        model="claude-haiku-4-5-20251001",
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        async for text_chunk in stream.text_stream:
            yield f"data: {json.dumps({'text': text_chunk})}\n\n"

        # Record actual token usage after stream completes
        if db is not None:
            try:
                final_msg = await stream.get_final_message()
                usage = final_msg.usage
                from app.services.usage_service import UsageService

                await UsageService(db).track_anthropic(
                    tokens_in=usage.input_tokens,
                    tokens_out=usage.output_tokens,
                )
                await db.commit()
            except Exception:
                await db.rollback()
                logger.warning("Failed to record Anthropic usage", exc_info=True)

    yield "data: [DONE]\n\n"
