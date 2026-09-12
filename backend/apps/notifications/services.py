from apps.notifications.models import Notification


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
    return obj
