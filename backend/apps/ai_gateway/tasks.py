import logging

from celery import shared_task
from django.db.models import F

from apps.ai_gateway.client import bulk_forward_interactions
from apps.ai_gateway.models import Interaction

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
BATCH_SIZE = 500


@shared_task(bind=True, max_retries=MAX_ATTEMPTS)
def deliver_user_batch(self, user_id, row_ids):
    """Deliver a single user's pending interactions to the AI service."""
    rows = list(
        Interaction.objects.filter(id__in=row_ids, delivered=False).order_by(
            "timestamp"
        )
    )
    if not rows:
        return {"status": "already-delivered", "count": 0}

    payload = [
        {
            "tmdb_id": r.tmdb_id,
            "content_type": r.content_type,
            "action": r.action,
            "rating_value": r.rating_value,
            "created_at": r.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
        }
        for r in rows
    ]

    try:
        bulk_forward_interactions(user_id, payload)
    except Exception as exc:
        Interaction.objects.filter(id__in=[r.id for r in rows]).update(
            attempts=F("attempts") + 1
        )
        logger.warning(
            "AI delivery failed, will retry",
            exc_info=True,
            extra={
                "user.id": str(user_id),
                "event.action": "ai_gateway.deliver",
                "task.name": self.name,
                "task.retries": self.request.retries,
            },
        )
        raise self.retry(exc=exc, countdown=30 * (2**self.request.retries))

    Interaction.objects.filter(id__in=[r.id for r in rows], delivered=False).update(
        delivered=True
    )
    logger.info(
        "Delivered interactions",
        extra={
            "user.id": str(user_id),
            "event.action": "ai_gateway.deliver",
            "task.name": self.name,
            "ai_gateway.interaction_count": len(payload),
        },
    )
    return {"status": "delivered", "count": len(payload)}


@shared_task
def drain_outbox():
    """Beat entrypoint: page undelivered rows and fan out one task per user."""
    pending = list(
        Interaction.objects.filter(delivered=False, attempts__lt=MAX_ATTEMPTS)
        .order_by("timestamp")
        .values_list("id", "user_id")[:BATCH_SIZE]
    )
    if not pending:
        return {"dispatched": 0}

    by_user = {}
    for row_id, user_id in pending:
        by_user.setdefault(user_id, []).append(row_id)

    for user_id, row_ids in by_user.items():
        deliver_user_batch.delay(user_id, row_ids)

    logger.info(
        "Dispatched interactions",
        extra={
            "event.action": "ai_gateway.drain",
            "task.name": "drain_outbox",
            "ai_gateway.interaction_count": len(pending),
            "ai_gateway.user_count": len(by_user),
        },
    )
    return {"dispatched": len(pending), "users": len(by_user)}
