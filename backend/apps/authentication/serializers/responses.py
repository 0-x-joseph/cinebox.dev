from rest_framework import serializers


class AuthNoticeSerializer(serializers.Serializer):
    status = serializers.CharField()
    detail = serializers.CharField()


class AuthSocialErrorSerializer(serializers.Serializer):
    error = serializers.CharField()
    detail = serializers.CharField()


class ProviderNotConfiguredSerializer(AuthSocialErrorSerializer):
    missing_settings = serializers.ListField(child=serializers.CharField())
