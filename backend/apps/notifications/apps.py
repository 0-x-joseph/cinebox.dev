from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    name = "apps.notifications"
    verbose_name = "Notification App"

    def ready(self):
        from . import signals  # noqa: F401
