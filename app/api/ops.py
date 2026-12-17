"""Operational API: DLQ inspection and requeue."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.api.errors import ProblemException
from app.identity import operator_identity
from app.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/ops", tags=["operations"])


@router.get("/dlq")
def inspect_dlq(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    store = request.app.state.dlq_store
    try:
        depth, messages = store.inspect(limit)
    except Exception as exc:
        logger.warning(
            "dlq inspection failed",
            extra={"event": "dlq_inspect_failed", "error": type(exc).__name__},
        )
        raise ProblemException(
            503,
            "DLQ unavailable",
            "The dead-letter queue could not be inspected.",
            "dlq_unavailable",
        ) from exc
    return {
        "depth": depth,
        "messages": [
            {
                "routing_key": item.routing_key,
                "headers": item.headers,
                "body_size": item.body_size,
                "message_id": item.message_id,
            }
            for item in messages
        ],
    }


@router.post("/dlq/requeue")
def requeue_dlq(
    request: Request,
    max_messages: int | None = Query(default=None, ge=1),
) -> dict[str, int]:
    settings = request.app.state.settings
    effective_max = settings.dlq_requeue_max_messages if max_messages is None else max_messages
    if effective_max > settings.dlq_requeue_max_messages:
        raise ProblemException(
            422,
            "Invalid requeue limit",
            f"max_messages must be <= {settings.dlq_requeue_max_messages}.",
            "invalid_query",
        )
    store = request.app.state.dlq_store
    try:
        requeued = store.requeue(effective_max)
    except Exception as exc:
        logger.warning(
            "dlq requeue failed",
            extra={
                "event": "dlq_requeue_failed",
                "error": type(exc).__name__,
                "actor": operator_identity(request, settings),
            },
        )
        raise ProblemException(
            503,
            "DLQ unavailable",
            "The dead-letter queue could not be requeued.",
            "dlq_unavailable",
        ) from exc
    logger.info(
        "dlq requeued",
        extra={
            "event": "dlq_requeued",
            "requeued": requeued,
            "requested_max": effective_max,
            "actor": operator_identity(request, settings),
        },
    )
    return {"requeued": requeued}
