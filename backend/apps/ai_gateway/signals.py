from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.activity.models import Activity
from apps.ai_gateway.mappers import activity_to_interaction
from apps.ai_gateway.models import Interaction
from apps.ai_gateway.serializers import InteractionSerializer


@receiver(post_save, sender=Activity)
def enqueue_ai_interaction(sender, instance, created, **kwargs):
    if not created:
        return

    event = activity_to_interaction(instance)

    if event is None:
        return

    serializer = InteractionSerializer(data=event)
    if serializer.is_valid():
        Interaction.objects.create(**serializer.validated_data)
