from celery import shared_task

from apps.ai_gateway.services.interactions import AIInteractionService


@shared_task
def deliver_user_batch(user_id, row_ids, claim_token=None):
    return AIInteractionService.deliver(user_id, row_ids, claim_token)


@shared_task
def drain_outbox():
    return AIInteractionService.drain()
