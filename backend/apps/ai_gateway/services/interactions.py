import logging
import uuid
from datetime import timedelta
from functools import partial

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.ai_gateway.client import AIClient
from apps.ai_gateway.mappers import activity_to_interaction
from apps.ai_gateway.models import Interaction
from apps.ai_gateway.serializers import InteractionSerializer

logger = logging.getLogger("trans")
MAX_ATTEMPTS = 5
BATCH_SIZE = 500
CLAIM_TTL_SECONDS = 120


class AIInteractionService:
    @classmethod
    def enqueue(cls, activity):
        event = activity_to_interaction(activity)
        if event is None:
            return None
        serializer = InteractionSerializer(data=event)
        if not serializer.is_valid():
            logger.warning(
                "AI interaction was invalid",
                extra={
                    "activity.id": activity.pk,
                    "activity.type": activity.event_type,
                },
            )
            return None
        return Interaction.objects.create(**serializer.validated_data)

    @classmethod
    def eligible(cls, now):
        return Interaction.objects.filter(
            delivered=False, attempts__lt=MAX_ATTEMPTS, available_at__lte=now
        ).filter(Q(claim_token__isnull=True) | Q(claimed_until__lte=now))

    @classmethod
    def drain(cls):
        with transaction.atomic():
            rows = list(
                cls.eligible(timezone.now())
                .select_for_update()
                .order_by("timestamp", "pk")[:BATCH_SIZE]
            )
            if not rows:
                return {"dispatched": 0}
            by_user = {}
            for row in rows:
                by_user.setdefault(row.user_id, []).append(row.pk)
            for user_id, row_ids in by_user.items():
                token = uuid.uuid4()
                Interaction.objects.filter(pk__in=row_ids).update(
                    claim_token=token,
                    claimed_until=timezone.now() + timedelta(seconds=CLAIM_TTL_SECONDS),
                    processing=False,
                )
                transaction.on_commit(partial(cls._dispatch, user_id, row_ids, token))
        return {"dispatched": len(rows), "users": len(by_user)}

    @classmethod
    def _dispatch(cls, user_id, row_ids, token):
        from apps.ai_gateway.tasks import deliver_user_batch

        try:
            deliver_user_batch.delay(user_id, row_ids, str(token))
        except Exception as exc:
            Interaction.objects.filter(
                user_id=user_id, pk__in=row_ids, claim_token=token, processing=False
            ).update(claim_token=None, claimed_until=None)
            logger.error(
                "AI delivery could not be queued",
                extra={"user.id": user_id, "error.type": type(exc).__name__},
            )

    @classmethod
    def claim(cls, user_id, row_ids, claim_token=None):
        now = timezone.now()
        token = uuid.UUID(str(claim_token)) if claim_token else uuid.uuid4()
        with transaction.atomic():
            rows = Interaction.objects.select_for_update().filter(
                user_id=str(user_id),
                pk__in=row_ids,
                delivered=False,
                attempts__lt=MAX_ATTEMPTS,
                available_at__lte=now,
            )
            if claim_token:
                rows = rows.filter(
                    claim_token=token, processing=False, claimed_until__gt=now
                )
            else:
                rows = rows.filter(
                    Q(claim_token__isnull=True) | Q(claimed_until__lte=now)
                )
            rows = list(rows.order_by("timestamp", "pk")[:BATCH_SIZE])
            if rows:
                Interaction.objects.filter(pk__in=[row.pk for row in rows]).update(
                    claim_token=token,
                    claimed_until=timezone.now() + timedelta(seconds=CLAIM_TTL_SECONDS),
                    processing=True,
                )
        return token, rows

    @classmethod
    def deliver(cls, user_id, row_ids, claim_token=None):
        token, rows = cls.claim(user_id, row_ids, claim_token)
        if not rows:
            return {"status": "already-delivered", "count": 0}
        payload = [
            {
                "tmdb_id": row.tmdb_id,
                "content_type": row.content_type,
                "action": row.action,
                "rating_value": row.rating_value,
                "created_at": row.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            }
            for row in rows
        ]
        owned = Interaction.objects.filter(
            user_id=str(user_id),
            pk__in=[row.pk for row in rows],
            claim_token=token,
            processing=True,
            delivered=False,
        )
        try:
            AIClient().bulk_forward_interactions(user_id, payload)
        except Exception as exc:
            with transaction.atomic():
                for row in rows:
                    owned.filter(pk=row.pk).update(
                        attempts=F("attempts") + 1,
                        available_at=timezone.now()
                        + timedelta(seconds=30 * 2**row.attempts),
                        claim_token=None,
                        claimed_until=None,
                        processing=False,
                    )
            logger.warning(
                "AI delivery failed",
                extra={"user.id": str(user_id), "error.type": type(exc).__name__},
            )
            raise
        count = owned.update(
            delivered=True, claim_token=None, claimed_until=None, processing=False
        )
        logger.info(
            "Delivered interactions",
            extra={"user.id": str(user_id), "ai_gateway.interaction_count": count},
        )
        return {"status": "delivered", "count": count}
