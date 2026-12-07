"""
In-Process Background Task Queues
Lightweight bounded asyncio queues for document processing and compliance audits.
"""

# shortcut: single-process in-memory queues with startup DB recovery; swap to Redis/Celery only if scaling past 1 replica.

import asyncio
import functools
import logging
from typing import Any, Callable, Coroutine, Optional

logger = logging.getLogger(__name__)

_DEFAULT_DOC_CONCURRENCY = 4
_DEFAULT_AUDIT_CONCURRENCY = 2

_task_queue: Optional[asyncio.Queue[str]] = None
_compliance_queue: Optional[asyncio.Queue[str]] = None


class _LoopQueue:
    """Lazy asyncio.Queue scoped to the currently running event loop."""

    def __init__(self) -> None:
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._queue: Optional[asyncio.Queue[str]] = None

    def get(self) -> asyncio.Queue[str]:
        try:
            loop: Optional[asyncio.AbstractEventLoop] = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        # WHY: pytest TestClient spins up a new event loop per test; rebinding when the
        # running loop changes prevents `Queue is bound to a different event loop`.
        if self._queue is None or (loop is not None and self._loop is not loop):
            self._queue = asyncio.Queue()
            self._loop = loop
        return self._queue


_doc_loop_queue = _LoopQueue()
_audit_loop_queue = _LoopQueue()


def get_queue() -> asyncio.Queue[str]:
    """Return the active document processing queue."""
    global _task_queue
    _task_queue = _doc_loop_queue.get()
    return _task_queue


def get_compliance_queue() -> asyncio.Queue[str]:
    """Return the active compliance audit queue."""
    global _compliance_queue
    _compliance_queue = _audit_loop_queue.get()
    return _compliance_queue


def _enqueue(queue: asyncio.Queue[str], item_id: str, label: str) -> None:
    try:
        queue.put_nowait(item_id)
        logger.info(f"{label} {item_id} enqueued.")
    except asyncio.QueueFull:
        logger.error(f"Failed to enqueue {label.lower()} {item_id}: Queue is full")


async def _run_worker(
    name: str,
    queue: asyncio.Queue[str],
    handler: Callable[[str], Coroutine[Any, Any, Any]],
    max_concurrent: int,
) -> None:
    """Drain items from `queue` concurrently up to `max_concurrent` in-flight tasks."""
    semaphore = asyncio.Semaphore(max_concurrent)
    in_flight: set[asyncio.Task[Any]] = set()
    logger.info(f"{name} started (max_concurrent={max_concurrent}).")

    def _on_task_done(task: asyncio.Task[Any], item_id: str) -> None:
        in_flight.discard(task)
        semaphore.release()
        # WHY: signal queue.task_done() only after the async job completes so queue.join() is accurate.
        queue.task_done()
        if not task.cancelled():
            exc = task.exception()
            if exc is not None:
                logger.error(
                    f"{name} task failed unexpectedly for {item_id}: {exc}",
                    exc_info=exc,
                )

    while True:
        try:
            item_id = await queue.get()
        except asyncio.CancelledError:
            logger.info(f"{name} cancelled.")
            break

        acquired = False
        try:
            await semaphore.acquire()
            acquired = True
            logger.info(f"{name} picked up item: {item_id}")
            task: asyncio.Task[Any] = asyncio.create_task(handler(item_id))
            in_flight.add(task)
            task.add_done_callback(functools.partial(_on_task_done, item_id=item_id))
        except asyncio.CancelledError:
            if acquired:
                semaphore.release()
            queue.task_done()
            logger.info(f"{name} cancelled while dispatching {item_id}.")
            break
        except Exception as e:
            if acquired:
                semaphore.release()
            queue.task_done()
            logger.error(f"{name} failed dispatching {item_id}: {e}", exc_info=True)

    if in_flight:
        pending = list(in_flight)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


async def document_worker() -> None:
    """Background worker that processes queued documents."""
    from app.services.document_service import process_document_async

    await _run_worker(
        "Document worker",
        get_queue(),
        process_document_async,
        _DEFAULT_DOC_CONCURRENCY,
    )


def enqueue_document_task(document_id: str) -> None:
    """Adds a document to the queue without blocking."""
    _enqueue(get_queue(), document_id, "Document")


async def compliance_worker() -> None:
    """Background worker that processes queued compliance audits."""
    from app.services.compliance_service import run_compliance_audit_async

    await _run_worker(
        "Compliance worker",
        get_compliance_queue(),
        run_compliance_audit_async,
        _DEFAULT_AUDIT_CONCURRENCY,
    )


async def enqueue_compliance_task(audit_id: str) -> None:
    """Adds a compliance audit to the queue without blocking."""
    _enqueue(get_compliance_queue(), audit_id, "Compliance audit")
