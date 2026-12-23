"""Extension points the document and case flow call. Default behaviour is the existing pipeline.

`on_document_replaced` is invoked exactly once per accepted replacement, after the new file is
stored and the old one retired. The default re-enqueues the new document for the AI worker (the
same call a normal upload makes). The supervisor can register extra handlers without editing the
route: `add_replacement_handler(fn)`; fn(app_id, doc_id, svc=...).
"""

from __future__ import annotations

from collections.abc import Callable

_extra: list[Callable[..., None]] = []


def add_replacement_handler(fn: Callable[..., None]) -> None:
    if fn not in _extra:
        _extra.append(fn)


def clear_replacement_handlers() -> None:
    _extra.clear()


def on_document_replaced(app_id: str, doc_id: str, *, svc) -> None:
    """Default: enqueue the replacement document (idempotent per file version)."""
    if svc.ai_queue is not None:
        from finai.ai.worker import enqueue_document

        # idempotent: the replacement flow has normally queued it already. No stage is written
        # here: by now the worker may have finished, and "waiting" would overwrite its result.
        enqueue_document(svc, svc.ai_queue, {"id": doc_id})
    for fn in list(_extra):
        fn(app_id, doc_id, svc=svc)
