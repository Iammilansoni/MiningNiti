"""Unit tests for the bounded background task queues."""

import asyncio

import pytest

from app.services import queue as queue_service

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_run_worker_calls_task_done_only_after_completion() -> None:
    q: asyncio.Queue[str] = asyncio.Queue()
    started = asyncio.Event()
    allow_finish = asyncio.Event()
    finished: list[str] = []

    async def handler(item_id: str) -> None:
        started.set()
        await allow_finish.wait()
        finished.append(item_id)

    worker = asyncio.create_task(
        queue_service._run_worker("test-worker", q, handler, max_concurrent=2)
    )
    q.put_nowait("doc-1")
    await started.wait()

    # While handler is still blocked, queue.join() must not complete yet.
    assert q._unfinished_tasks == 1  # type: ignore[attr-defined]
    assert finished == []

    allow_finish.set()
    await asyncio.wait_for(q.join(), timeout=2.0)
    assert finished == ["doc-1"]

    worker.cancel()
    await worker


@pytest.mark.asyncio
async def test_run_worker_bounds_concurrency() -> None:
    q: asyncio.Queue[str] = asyncio.Queue()
    active = 0
    peak = 0
    lock = asyncio.Lock()

    async def handler(item_id: str) -> None:
        nonlocal active, peak
        async with lock:
            active += 1
            peak = max(peak, active)
        await asyncio.sleep(0.03)
        async with lock:
            active -= 1

    worker = asyncio.create_task(
        queue_service._run_worker("bounded-worker", q, handler, max_concurrent=2)
    )
    for i in range(5):
        q.put_nowait(f"item-{i}")

    await asyncio.wait_for(q.join(), timeout=3.0)
    assert peak == 2

    worker.cancel()
    await worker


def test_get_queue_rebinds_across_event_loops() -> None:
    async def grab_and_await() -> asyncio.Queue[str]:
        q = queue_service.get_queue()
        q.put_nowait("probe")
        assert await q.get() == "probe"
        q.task_done()
        return q

    q1 = asyncio.run(grab_and_await())
    q2 = asyncio.run(grab_and_await())
    assert q1 is not q2
