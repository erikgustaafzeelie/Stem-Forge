from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncGenerator
from typing import Any

import redis

from app.core.config import get_settings
from app.db.models import JobStatus

TERMINAL_STATUSES: frozenset[str] = frozenset(
    {JobStatus.COMPLETE.value, JobStatus.ERROR.value, JobStatus.CANCELLED.value, JobStatus.EXPIRED.value}
)


def stream_key(job_id: str) -> str:
    return f"job:{job_id}:events"


def get_redis_client(redis_url: str | None = None) -> redis.Redis:
    url = redis_url or get_settings().redis_url
    return redis.Redis.from_url(url, decode_responses=True)


def publish_job_event(
    redis_client: redis.Redis,
    job_id: str,
    event_type: str,
    payload: dict[str, Any],
    ttl_seconds: int = 86400,
) -> str:
    """Append a job event to its Redis Stream and refresh TTL."""
    key = stream_key(job_id)
    entry_id = redis_client.xadd(
        key,
        {"event": event_type, "data": json.dumps(payload)},
        maxlen=500,
        approximate=True,
    )
    redis_client.expire(key, ttl_seconds)
    return str(entry_id)


def delete_job_stream(redis_client: redis.Redis, job_id: str) -> None:
    redis_client.delete(stream_key(job_id))


def read_events_since(
    redis_client: redis.Redis,
    job_id: str,
    last_event_id: str = "0-0",
    count: int = 100,
) -> list[tuple[str, str, dict[str, Any]]]:
    """Read stream entries strictly after `last_event_id`."""
    key = stream_key(job_id)
    response = redis_client.xread({key: last_event_id}, count=count)
    results: list[tuple[str, str, dict[str, Any]]] = []
    if not response:
        return results
    for _stream_name, entries in response:
        for entry_id, fields in entries:
            event_type = fields.get("event", "progress")
            raw_data = fields.get("data", "{}")
            try:
                data = json.loads(raw_data)
            except json.JSONDecodeError:
                data = {"raw": raw_data}
            results.append((str(entry_id), event_type, data))
    return results


def format_sse(event_type: str, data: dict[str, Any], event_id: str | None = None) -> str:
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event_type}")
    lines.append(f"data: {json.dumps(data)}")
    return "\n".join(lines) + "\n\n"


async def sse_event_generator(
    redis_client: redis.Redis,
    job_id: str,
    initial_snapshot: dict[str, Any],
    last_event_id: str | None = None,
    heartbeat_interval: float = 15.0,
    poll_interval: float = 0.25,
) -> AsyncGenerator[str, None]:
    """Async SSE generator with Last-Event-ID replay, initial snapshot, and heartbeats."""
    # Emit initial snapshot immediately so clients sync state on connect
    snapshot_status = str(initial_snapshot.get("status", "queued"))
    if not last_event_id:
        yield format_sse("snapshot", initial_snapshot)
        if snapshot_status in TERMINAL_STATUSES:
            yield format_sse(snapshot_status, initial_snapshot)
            return

    cursor = last_event_id or "0-0"
    last_heartbeat = time.monotonic()

    while True:
        entries = await asyncio.to_thread(read_events_since, redis_client, job_id, cursor, 50)
        if entries:
            for entry_id, event_type, data in entries:
                cursor = entry_id
                yield format_sse(event_type, data, event_id=entry_id)
                status = str(data.get("status", ""))
                if event_type in TERMINAL_STATUSES or status in TERMINAL_STATUSES:
                    return
            last_heartbeat = time.monotonic()
        else:
            now = time.monotonic()
            if now - last_heartbeat >= heartbeat_interval:
                yield ": heartbeat\n\n"
                last_heartbeat = now
            await asyncio.sleep(poll_interval)
