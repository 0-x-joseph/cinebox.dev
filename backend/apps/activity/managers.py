from django.db import models
from django.utils import timezone


class ActivityQuerySet(models.QuerySet):
    def for_user(self, user_id):
        return self.filter(user_id=user_id)

    def for_event(self, event_type):
        return self.filter(event_type=event_type)

    def since(self, hours=24):
        d = timezone.now() - timezone.timedelta(hours=hours)
        return self.filter(timestamp__gte=d)

    def recent(self, limit=50):
        return self.order_by("-timestamp")[:limit]
