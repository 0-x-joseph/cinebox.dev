from django.apps import AppConfig


class AIGatewayConfig(AppConfig):
    name = "apps.ai_gateway"
    verbose_name = "AI Gateway"

    def ready(self):
        import apps.ai_gateway.signals  # noqa: F401
