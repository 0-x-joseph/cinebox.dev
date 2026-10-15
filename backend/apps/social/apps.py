from django.apps import AppConfig


class SocialConfig(AppConfig):
    name = "apps.social"

    def ready(self):
        import apps.social.signals  # noqa: F401 -- Connect model signal receivers.
