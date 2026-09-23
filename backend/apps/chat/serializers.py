from rest_framework import serializers


class ChatMemberSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)


class MessageSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    conversation = serializers.IntegerField(read_only=True)
    sender = serializers.IntegerField(read_only=True, allow_null=True)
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
    user_id = serializers.IntegerField()


class CreateGroupSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    member_ids = serializers.ListField(
        child=serializers.IntegerField(), min_length=1, max_length=200
    )


class OnlineStatusSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    online = serializers.BooleanField()


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()

    class Meta:
        ref_name = "ChatError"


# --- WebSocket frames -------------------------------------------------------


class ChatSendFrameSerializer(serializers.Serializer):
    """Client -> server frame on ws/chat/<conversation_id>/."""

    action = serializers.ChoiceField(choices=["send", "ping"], default="send")
    body = serializers.CharField(required=False, allow_blank=True, default="")
    client_msg_id = serializers.CharField(
        required=False, allow_null=True, max_length=64, default=None
    )

    class Meta:
        ref_name = "ChatSendFrame"


class ChatMessageEventSerializer(serializers.Serializer):
    """Server -> client frame: a new message in the conversation."""

    type = serializers.CharField(default="message")
    message = MessageSerializer()
    client_msg_id = serializers.CharField(
        required=False, allow_null=True, max_length=64, default=None
    )

    class Meta:
        ref_name = "ChatMessageEvent"


class ChatErrorEventSerializer(serializers.Serializer):
    """Server -> client frame: the frame was refused."""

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
    """Client -> server frame on ws/presence/."""

    action = serializers.CharField(default="heartbeat")

    class Meta:
        ref_name = "PresenceHeartbeatFrame"


class PresenceHeartbeatAckSerializer(serializers.Serializer):
    action = serializers.CharField(default="heartbeat_ack")
    online = serializers.BooleanField()

    class Meta:
        ref_name = "PresenceHeartbeatAck"


class PresenceEventSerializer(serializers.Serializer):
    """Server -> client frame: a user came online or went offline."""

    type = serializers.CharField(default="presence")
    event = serializers.ChoiceField(choices=["online", "offline"])
    user_id = serializers.IntegerField()

    class Meta:
        ref_name = "PresenceEvent"
