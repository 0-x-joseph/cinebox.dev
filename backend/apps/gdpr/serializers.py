from rest_framework import serializers

from .models import ExportRequest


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
