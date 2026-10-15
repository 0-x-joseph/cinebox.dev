from django.apps import AppConfig


class AuthenticationConfig(AppConfig):
    name = "apps.authentication"

    def ready(self):
        from allauth.socialaccount.providers import registry

        # Register the project's OAuth providers before loading the registry.
        from apps.authentication import providers  # noqa: F401

        registry.load()
