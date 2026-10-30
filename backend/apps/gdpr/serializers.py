from rest_framework import serializers

from apps.gdpr.models import ExportRequest


class ExportRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExportRequest
        fields = [
            "id",
            "status",
            "size_bytes",
            "expires_at",
            "created_at",
            "completed_at",
        ]
        read_only_fields = fields


class ExportMessageSerializer(serializers.Serializer):
    detail = serializers.CharField(read_only=True)


class ExportLinkResponseSerializer(ExportMessageSerializer):
    expires_in = serializers.IntegerField(min_value=1, required=False)
