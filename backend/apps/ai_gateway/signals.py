from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.activity.models import Activity
from apps.ai_gateway.services.interactions import AIInteractionService


@receiver(post_save, sender=Activity)
def enqueue_ai_interaction(sender, instance, created, **kwargs):
    if not created or kwargs.get("raw"):
        return

    AIInteractionService.enqueue(instance)
