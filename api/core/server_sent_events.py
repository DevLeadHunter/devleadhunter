"""Server-sent events: the steps of a slow piece of work (an email being written), sent to the page as they come."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping

from pydantic import BaseModel

SERVER_SENT_EVENTS_HEADERS: dict[str, str] = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


async def server_sent_events(
    events: AsyncIterator[BaseModel | None], event_names: Mapping[type[BaseModel], str]
) -> AsyncIterator[str]:
    """
    The steps of a piece of work as server-sent events; a quiet spell sends a comment so no proxy cuts the stream.

    Args:
        events: The steps, None for a quiet spell.
        event_names: The event name of each kind of step.

    Returns:
        The ``text/event-stream`` lines.
    """
    async for event in events:
        if event is None:
            yield ": keep-alive\n\n"
            continue
        yield f"event: {event_names[type(event)]}\ndata: {event.model_dump_json()}\n\n"
