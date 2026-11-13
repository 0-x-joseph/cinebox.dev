from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import PolymorphicProxySerializer, extend_schema_field
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination

from apps.notifications.models import Notification
from apps.notifications.services import NotificationService
from apps.users.models import User
from apps.users.serializers import AvatarField


@extend_schema_field(OpenApiTypes.URI)
class NotificationAvatarField(AvatarField):
    pass


class NotificationActorSerializer(serializers.ModelSerializer):
    avatar = NotificationAvatarField(allow_null=True)

    class Meta:
        model = User
        fields = ["id", "username", "display_name", "avatar"]
        read_only_fields = fields


class NotificationMediaSerializer(serializers.Serializer):
    tmdb_id = serializers.IntegerField()
    media_type = serializers.CharField()
    title = serializers.CharField()
    poster_path = serializers.CharField(allow_null=True)


class NotificationPostSubjectSerializer(serializers.Serializer):
    kind = serializers.CharField()
    id = serializers.IntegerField()
    available = serializers.BooleanField()
    root_id = serializers.IntegerField(allow_null=True)
    parent_id = serializers.IntegerField(allow_null=True)
    title = serializers.CharField(allow_null=True)
    excerpt = serializers.CharField(allow_null=True)
    is_deleted = serializers.BooleanField()
    media = NotificationMediaSerializer()


class NotificationUserSubjectSerializer(serializers.Serializer):
    kind = serializers.CharField()
    id = serializers.UUIDField()
    available = serializers.BooleanField()
    profile = NotificationActorSerializer()


class NotificationUnavailableSubjectSerializer(serializers.Serializer):
    kind = serializers.CharField()
    id = serializers.CharField()
    available = serializers.BooleanField()


class NotificationExportSubjectSerializer(serializers.Serializer):
    kind = serializers.CharField()
    id = serializers.UUIDField()
    available = serializers.BooleanField()
    status = serializers.CharField()
    expires_at = serializers.DateTimeField()


class NotificationSerializer(serializers.ModelSerializer):
    actor = NotificationActorSerializer(read_only=True, allow_null=True)
    subject = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = ["id", "event_type", "actor", "subject", "read", "timestamp"]
        read_only_fields = fields

    @extend_schema_field(
        PolymorphicProxySerializer(
            component_name="NotificationSubject",
            serializers=[
                NotificationPostSubjectSerializer,
                NotificationUserSubjectSerializer,
                NotificationExportSubjectSerializer,
                NotificationUnavailableSubjectSerializer,
            ],
            resource_type_field_name=None,
        )
    )
    def get_subject(self, obj):
        kind = obj.content_type.model
        if (obj.content_type.app_label, kind) == ("gdpr", "exportrequest"):
            kind = "export"
        if hasattr(obj, "_notification_subject"):
            target = obj._notification_subject
        elif kind == "export":
            NotificationService.hydrate_subjects([obj])
            target = obj._notification_subject
        else:
            target = obj.target
        if kind == "export":
            if target is None or target.user_id != obj.recipient_id:
                return {"kind": kind, "id": obj.object_id, "available": False}
            return {
                "kind": kind,
                "id": str(target.pk),
                "available": target.status == target.Status.READY
                and not target.is_expired,
                "status": target.status,
                "expires_at": target.expires_at.isoformat(),
            }
        if target is None or kind not in ("user", "post"):
            return {"kind": kind, "id": obj.object_id, "available": False}
        if kind == "user":
            return {
                "kind": "user",
                "id": str(target.pk),
                "available": True,
                "profile": NotificationActorSerializer(target).data,
            }
        return {
            "kind": "post",
            "id": target.pk,
            "available": True,
            "root_id": target.root_id or target.pk,
            "parent_id": target.parent_id,
            "title": None if target.is_deleted else target.title,
            "excerpt": None if target.is_deleted else target.body[:240],
            "is_deleted": target.is_deleted,
            "media": NotificationMediaSerializer(target.media).data,
        }


class NotificationPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    next = serializers.URLField(read_only=True, allow_null=True)
    previous = serializers.URLField(read_only=True, allow_null=True)
    results = NotificationSerializer(many=True, read_only=True)

    @classmethod
    def paginate(cls, queryset, request):
        paginator = PageNumberPagination()
        paginator.page_size = 20
        page = paginator.paginate_queryset(queryset, request)
        NotificationService.hydrate_subjects(page)
        return cls(
            {
                "count": paginator.page.paginator.count,
                "next": paginator.get_next_link(),
                "previous": paginator.get_previous_link(),
                "results": page,
            },
            context={"request": request},
        ).data


class NotificationReadRequestSerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)


class NotificationUnreadCountSerializer(serializers.Serializer):
    unread_count = serializers.IntegerField(min_value=0, read_only=True)


class NotificationReadSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    read = serializers.BooleanField(read_only=True)


class NotificationsReadAllSerializer(serializers.Serializer):
    updated = serializers.IntegerField(min_value=0, read_only=True)
