from django.db import models

from apps.social.models import Block


class NotificationQuerySet(models.QuerySet):
    def inbox_for(self, user):
        blocked = Block.objects.filter(blocker=user).values("blocked_id")
        blockers = Block.objects.filter(blocked=user).values("blocker_id")
        return (
            self.filter(recipient=user)
            .exclude(actor_id__in=blocked)
            .exclude(actor_id__in=blockers)
        )

    def unread(self):
        return self.filter(read=False)

    def with_display_relations(self):
        return self.select_related("actor", "content_type")

    def read_before(self, cutoff):
        return self.filter(read=True, timestamp__lt=cutoff)
