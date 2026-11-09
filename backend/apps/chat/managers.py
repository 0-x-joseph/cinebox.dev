from datetime import datetime, timezone

from django.db import models
from django.db.models.functions import Coalesce

UNREAD_FLOOR = datetime(2026, 1, 1, tzinfo=timezone.utc)


class ConversationQuerySet(models.QuerySet):
    def for_user(self, user):
        return self.filter(participants__user=user)

    def direct_between(self, user, other):
        return (
            self.filter(kind="direct", participants__user=user)
            .filter(participants__user=other)
            .distinct()
        )

    def with_last_message_id(self):
        from apps.chat.models import Message

        last = Message.objects.for_conversation(models.OuterRef("pk")).newest()
        return self.annotate(last_message_id=models.Subquery(last.values("id")[:1]))

    def recently_active(self):
        return self.order_by("-updated_at")


class ParticipantQuerySet(models.QuerySet):
    def for_conversation(self, conversation_id):
        return self.filter(conversation_id=conversation_id)

    def for_user(self, user):
        return self.filter(user=user)

    def with_user(self):
        return self.select_related("user")

    def with_unread_count(self):
        from apps.chat.models import Message

        unread = (
            Message.objects.for_conversation(models.OuterRef("conversation_id"))
            .exclude(sender_id=models.OuterRef("user_id"))
            .filter(
                created_at__gt=Coalesce(
                    models.OuterRef("last_read_at"), models.Value(UNREAD_FLOOR)
                )
            )
            .order_by()
            .values("conversation_id")
            .annotate(total=models.Count("id"))
            .values("total")[:1]
        )
        return self.annotate(
            unread_count=Coalesce(
                models.Subquery(unread, output_field=models.IntegerField()),
                models.Value(0),
            )
        )

    def advance_read_marker(self, timestamp):
        return self.filter(
            models.Q(last_read_at__isnull=True) | models.Q(last_read_at__lt=timestamp)
        ).update(last_read_at=timestamp)


class MessageQuerySet(models.QuerySet):
    def for_conversation(self, conversation_id):
        return self.filter(conversation_id=conversation_id)

    def with_sender(self):
        return self.select_related("sender")

    def newest(self):
        return self.order_by("-id")
