from django.apps import AppConfig


class AIGatewayConfig(AppConfig):
    name = "ai_gateway"
    verbose_name = "AI Gateway"

    def ready(self):
        import ai_gateway.signals  # noqa: F401
