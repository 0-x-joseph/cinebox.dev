import uuid

from rest_framework import serializers


class MessageHistoryQuerySerializer(serializers.BaseSerializer):
    def to_internal_value(self, data):
        try:
            limit, offset = int(data.get("limit", 30)), int(data.get("offset", 0))
        except TypeError, ValueError:
            raise serializers.ValidationError(
                {"error": "limit and offset must be integers."}
            )
        if not 1 <= limit <= 100:
            raise serializers.ValidationError(
                {"error": "limit must be between 1 and 100."}
            )
        if offset < 0:
            raise serializers.ValidationError({"error": "offset must be >= 0."})
        return {"limit": limit, "offset": offset}


class PresenceQuerySerializer(serializers.BaseSerializer):
    def to_internal_value(self, data):
        raw = (data.get("ids") or "").strip()
        try:
            ids = [uuid.UUID(part.strip()) for part in raw.split(",") if part.strip()]
        except ValueError:
            raise serializers.ValidationError(
                {"error": "ids must be a comma-separated list of user UUIDs."}
            )
        if len(ids) > 200:
            raise serializers.ValidationError(
                {"error": "Cannot check more than 200 users at once."}
            )
        return {"user_ids": ids}


class ChatMemberSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    username = serializers.CharField(read_only=True)


class MessageSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    conversation = serializers.IntegerField(read_only=True)
    sender = serializers.UUIDField(read_only=True, allow_null=True)
    sender_username = serializers.CharField(read_only=True, allow_null=True)
    body = serializers.CharField(read_only=True)
    created_at = serializers.CharField(read_only=True, allow_null=True)


class ConversationSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    kind = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True, allow_blank=True)
    members = ChatMemberSerializer(many=True, read_only=True)
    last_message = MessageSerializer(read_only=True, allow_null=True)
    unread_count = serializers.IntegerField(read_only=True)
    created_at = serializers.CharField(read_only=True, allow_null=True)
    updated_at = serializers.CharField(read_only=True, allow_null=True)


class ConversationListSerializer(serializers.Serializer):
    """Matches the view payload before the response renderer re-shapes it."""

    count = serializers.IntegerField()
    results = ConversationSerializer(many=True)


class MessageHistorySerializer(serializers.Serializer):
    count = serializers.IntegerField()
    results = MessageSerializer(many=True)


class CreateDirectSerializer(serializers.Serializer):
    user_id = serializers.UUIDField()


class CreateGroupSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    member_ids = serializers.ListField(
        child=serializers.UUIDField(), min_length=1, max_length=200
    )


class OnlineStatusSerializer(serializers.Serializer):
    user_id = serializers.UUIDField()
    online = serializers.BooleanField()


class OnlineStatusResponseSerializer(serializers.Serializer):
    results = OnlineStatusSerializer(many=True)


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()

    class Meta:
        ref_name = "ChatError"


class ChatSendFrameSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["send", "ping"], default="send")
    body = serializers.CharField(required=False, allow_blank=True, default="")
    client_msg_id = serializers.JSONField(required=False, allow_null=True, default=None)

    def to_internal_value(self, data):
        action = data.get("action", "send")
        if action not in ("send", "ping"):
            raise serializers.ValidationError(
                {"code": "unknown_action", "detail": f"Unknown action: {action}."}
            )
        return {
            "action": action,
            "body": data.get("body", ""),
            "client_msg_id": data.get("client_msg_id"),
        }

    class Meta:
        ref_name = "ChatSendFrame"


class ChatMessageEventSerializer(serializers.Serializer):
    type = serializers.CharField(default="message")
    message = MessageSerializer()
    client_msg_id = serializers.JSONField(required=False, allow_null=True, default=None)

    class Meta:
        ref_name = "ChatMessageEvent"


class ChatErrorEventSerializer(serializers.Serializer):
    type = serializers.CharField(default="error")
    code = serializers.CharField(
        help_text="One of: invalid_json, invalid_frame, unknown_action, "
        "invalid_message, blocked."
    )
    detail = serializers.CharField()

    class Meta:
        ref_name = "ChatErrorEvent"


class ChatPongFrameSerializer(serializers.Serializer):
    action = serializers.CharField(default="pong")

    class Meta:
        ref_name = "ChatPongFrame"


class PresenceHeartbeatFrameSerializer(serializers.Serializer):
    action = serializers.CharField(default="heartbeat")

    class Meta:
        ref_name = "PresenceHeartbeatFrame"


class PresenceHeartbeatAckSerializer(serializers.Serializer):
    action = serializers.CharField(default="heartbeat_ack")
    online = serializers.BooleanField()

    class Meta:
        ref_name = "PresenceHeartbeatAck"


class PresenceEventSerializer(serializers.Serializer):
    type = serializers.CharField(default="presence")
    event = serializers.ChoiceField(choices=["online", "offline"])
    user_id = serializers.UUIDField()

    class Meta:
        ref_name = "PresenceEvent"
