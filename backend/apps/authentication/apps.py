from django.apps import AppConfig


class AuthenticationConfig(AppConfig):
    name = "apps.authentication"

    def ready(self):
        from allauth.socialaccount.providers import registry

        from apps.authentication.providers import FortyTwoProvider

        registry.register(FortyTwoProvider)
        registry.load()
