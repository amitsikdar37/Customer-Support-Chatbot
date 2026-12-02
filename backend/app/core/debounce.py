import asyncio
import uuid
from collections.abc import Awaitable, Callable
import redis.asyncio as redis
from app.config import get_settings

# Callback signature: (conversation_id, merged_text, turn_id) -> None
FlushCallback = Callable[[int, str, str], Awaitable[None]]


async def is_duplicate_message(redis_client: redis.Redis, message_id: str | int) -> bool:
    """
    Atomically record message_id for 1 hour.
    Returns True if this message was ALREADY seen (duplicate), False if it is new.
    """
    key = f"dedup:msg:{message_id}"
    was_set = await redis_client.set(key, "1", nx=True, ex=3600)
    return was_set is None


async def enqueue_and_schedule(
    redis_client: redis.Redis,
    conversation_id: int,
    message_id: str | int,
    text: str,
    on_flush: FlushCallback,
    debounce_seconds: float | None = None,
) -> tuple[bool, asyncio.Task | None]:
    """
    1. Drop duplicate message_ids immediately.
    2. Atomically push message text into buf:conv:{id} and bump buf:ver:{id}.
    3. Schedule an async debounce timer that only flushes if no newer message arrived.

    Returns (accepted, background_task).
    """
    if await is_duplicate_message(redis_client, message_id):
        return False, None

    buf_key = f"buf:conv:{conversation_id}"
    ver_key = f"buf:ver:{conversation_id}"

    # Atomic MULTI/EXEC: push text + bump version together
    async with redis_client.pipeline(transaction=True) as pipe:
        pipe.rpush(buf_key, text)
        pipe.expire(buf_key, 60)
        pipe.incr(ver_key)
        pipe.expire(ver_key, 60)
        _, _, version, _ = await pipe.execute()

    delay = (
        debounce_seconds
        if debounce_seconds is not None
        else float(get_settings().DEBOUNCE_SECONDS)
    )

    task = asyncio.create_task(
        _wait_and_flush(redis_client, conversation_id, int(version), delay, on_flush)
    )
    return True, task


async def _wait_and_flush(
    redis_client: redis.Redis,
    conversation_id: int,
    expected_version: int,
    delay: float,
    on_flush: FlushCallback,
) -> None:
    """Wait for `delay` seconds of silence, then flush if version still matches."""
    await asyncio.sleep(delay)

    buf_key = f"buf:conv:{conversation_id}"
    ver_key = f"buf:ver:{conversation_id}"

    current_ver = await redis_client.get(ver_key)
    if current_ver is None or int(current_ver) != expected_version:
        # A newer message arrived during the wait window; let its timer flush.
        return

    # Atomically read all buffered messages and delete the buffer in one transaction
    async with redis_client.pipeline(transaction=True) as pipe:
        pipe.lrange(buf_key, 0, -1)
        pipe.delete(buf_key)
        results = await pipe.execute()

    messages: list[str] = results[0]
    if not messages:
        return

    merged_text = "\n".join(messages)
    turn_id = str(uuid.uuid4())
    await on_flush(conversation_id, merged_text, turn_id)