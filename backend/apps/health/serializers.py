from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.health.services import CheckStatus


class BasicHealthSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["healthy"])
    message = serializers.CharField()


class LivenessSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["live"])


class HealthCheckSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=CheckStatus)
    detail = serializers.CharField(required=False)


class DetailedHealthSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=CheckStatus)
    checks = serializers.SerializerMethodField()

    @extend_schema_field(serializers.DictField(child=HealthCheckSerializer()))
    def get_checks(self, report):
        return {
            check.name: {
                "status": check.status,
                **({"detail": check.detail} if check.detail else {}),
            }
            for check in report.checks
        }


class ReadinessSerializer(serializers.Serializer):
    status = serializers.SerializerMethodField()
    checks = serializers.SerializerMethodField()
    details = serializers.SerializerMethodField()

    @extend_schema_field(serializers.ChoiceField(choices=["ready", "not_ready"]))
    def get_status(self, report):
        return "ready" if report.ready else "not_ready"

    @extend_schema_field(
        serializers.DictField(
            child=serializers.ChoiceField(choices=["ready", "not_ready"])
        )
    )
    def get_checks(self, report):
        return {
            check.name: "ready" if check.ok else "not_ready" for check in report.checks
        }

    def get_details(self, report) -> dict[str, str]:
        return {check.name: check.detail for check in report.checks if check.detail}
