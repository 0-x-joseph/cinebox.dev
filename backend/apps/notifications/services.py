from apps.notifications.models import Notification
from apps.notifications.serializers import NotificationSerializer
from core.cache import CACHE_VERSION, cache_delete, cached

NOTIFICATION_LIST_TTL = 300


def notify(recipient, actor, event_type, target):
    """
    Public service to create a notification linked to a real model instance.

    Usage:
        from apps.activity.choices import EventType

        notify(
            actor=request.user,
            recipient=review.author,
            event_type=EventType.REVIEWED,
            target=review  # The actual Review model instance
        )
    """

    if actor == recipient:
        return None
    obj = Notification.objects.create(
        recipient=recipient,
        actor=actor,
        event_type=event_type,
        target=target,
    )
    invalidate_notification_list(obj.recipient_id)
    return obj


def _notification_list_key(user_id):
    return f"notifications:list:{CACHE_VERSION}:{user_id}"


def get_user_notifications(user_id):
    def load():
        qs = (
            Notification.objects.filter(recipient_id=user_id)
            .select_related("actor", "recipient")
            .order_by("-timestamp")
        )
        return NotificationSerializer(qs, many=True).data

    return cached(_notification_list_key(user_id), NOTIFICATION_LIST_TTL, load)


def invalidate_notification_list(user_id):
    cache_delete(_notification_list_key(user_id))
