import copy
import uuid

from django.contrib.auth import get_user_model
from django.core.cache import cache as django_cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.chat.exceptions import (
    BlockedUserError,
    ConversationNotFound,
    InvalidConversationError,
    InvalidMessageError,
    NotParticipantError,
)
from apps.chat.models import Conversation, ConversationParticipant, Message
from apps.social.models import Block
from apps.social.services.common import lock_user_pair
from core.cache import (
    CACHE_VERSION,
    cache_delete,
    cache_get,
    cache_set,
    cached_namespace,
    invalidate_namespaces,
)

CACHE_PREFIX = f"chat:{CACHE_VERSION}"
CONV_LIST_TTL = 30
NAMESPACE_TTL = 60 * 60 * 24 * 30
MAX_BODY_LENGTH = 2000
HISTORY_DEFAULT_LIMIT = 30
HISTORY_MAX_LIMIT = 100

User = get_user_model()


class ConversationAccessService:
    @classmethod
    def participant_ids(cls, conversation):
        conv_id = (
            conversation.pk if isinstance(conversation, Conversation) else conversation
        )
        return sorted(
            ConversationParticipant.objects.for_conversation(conv_id).values_list(
                "user_id", flat=True
            )
        )

    @classmethod
    def invalidate(cls, conversation, *, user_ids=()):
        ChatService.invalidate_conversations(
            [
                conversation.pk
                if isinstance(conversation, Conversation)
                else conversation
            ],
            user_ids=user_ids,
        )

    @classmethod
    def is_participant(cls, user, conversation):
        if user is None or getattr(user, "is_anonymous", False):
            return False
        conv_id = (
            conversation.pk if isinstance(conversation, Conversation) else conversation
        )
        return (
            ConversationParticipant.objects.for_conversation(conv_id)
            .for_user(user)
            .exists()
        )

    @classmethod
    def require_participant(cls, user, conversation, *, lock=False):
        rows = ConversationParticipant.objects.for_conversation(
            conversation.pk
        ).for_user(user)
        if lock:
            rows = rows.select_for_update()
        if not rows.exists():
            raise NotParticipantError("You are not a participant of this conversation.")

    @classmethod
    def require_access(cls, user, conversation_id):
        conv = ChatService.get_conversation(conversation_id)
        cls.require_participant(user, conv)
        return conv

    @classmethod
    def is_blocked(cls, user, other_id):
        if user is None or other_id is None or str(user.pk) == str(other_id):
            return False
        return Block.objects.filter(
            Q(blocker_id=user.pk, blocked_id=other_id)
            | Q(blocker_id=other_id, blocked_id=user.pk)
        ).exists()

    @classmethod
    def require_unblocked(cls, user, other_id):
        if cls.is_blocked(user, other_id):
            raise BlockedUserError("Messaging is not allowed between these users.")


class ChatService:
    @classmethod
    def get_conversation(cls, conversation_id):
        try:
            return Conversation.objects.get(pk=conversation_id)
        except Conversation.DoesNotExist:
            raise ConversationNotFound(f"Conversation {conversation_id} not found.")

    @classmethod
    def _bump_lists(cls, user_ids):
        invalidate_namespaces(
            CACHE_PREFIX,
            [f"user:{uid}:conversations" for uid in user_ids],
            NAMESPACE_TTL,
        )

    @classmethod
    def invalidate_conversations(cls, conversation_ids, *, user_ids=()):
        participants = ConversationParticipant.objects.filter(
            conversation_id__in=conversation_ids
        )
        cls._bump_lists([*user_ids, *participants.values_list("user_id", flat=True)])

    @classmethod
    @transaction.atomic
    def create_direct(cls, user, other_user):
        if user.pk == other_user.pk:
            raise InvalidConversationError(
                "Cannot create a direct conversation with yourself."
            )
        lock_user_pair(*sorted((user, other_user), key=lambda member: member.pk))
        ConversationAccessService.require_unblocked(user, other_user.pk)
        for conv in Conversation.objects.direct_between(user, other_user):
            if ConversationAccessService.participant_ids(conv) == sorted(
                [user.pk, other_user.pk]
            ):
                return conv, False
        conv = Conversation.objects.create(
            kind=Conversation.Kind.DIRECT, created_by=user
        )
        ConversationParticipant.objects.bulk_create(
            [
                ConversationParticipant(conversation=conv, user=user),
                ConversationParticipant(conversation=conv, user=other_user),
            ]
        )
        cls._bump_lists([user.pk, other_user.pk])
        return conv, True

    @classmethod
    @transaction.atomic
    def create_group(cls, user, name, member_ids):
        name = (name or "").strip()
        if not name:
            raise InvalidConversationError("Group conversations require a name.")
        unique_ids = sorted({uuid.UUID(str(i)) for i in (member_ids or [])} - {user.pk})
        if not unique_ids:
            raise InvalidConversationError(
                "Group conversations require at least one other member."
            )
        members = list(User.objects.filter(pk__in=unique_ids))
        if len(members) != len(unique_ids):
            missing = sorted(set(unique_ids) - {member.pk for member in members})
            raise InvalidConversationError(f"Users not found: {missing}.")
        conv = Conversation.objects.create(
            kind=Conversation.Kind.GROUP, name=name[:255], created_by=user
        )
        ConversationParticipant.objects.bulk_create(
            [
                ConversationParticipant(conversation=conv, user=member)
                for member in [user, *members]
            ]
        )
        cls._bump_lists([user.pk, *unique_ids])
        return conv

    @classmethod
    def _validate_body(cls, body):
        if body is None:
            body = ""
        if not isinstance(body, str):
            raise InvalidMessageError("Message body must be a string.")
        text = body.strip()
        if not text:
            raise InvalidMessageError("Message body must not be empty.")
        if len(text) > MAX_BODY_LENGTH:
            raise InvalidMessageError(
                f"Message body must be at most {MAX_BODY_LENGTH} characters."
            )
        return text

    @classmethod
    @transaction.atomic
    def send_message(cls, user, conversation_id, body):
        text = cls._validate_body(body)
        conv = cls.get_conversation(conversation_id)
        if conv.kind == Conversation.Kind.DIRECT:
            ids = ConversationAccessService.participant_ids(conv)
            others = [uid for uid in ids if uid != user.pk]
            if len(ids) == 2 and len(others) == 1:
                lock_user_pair(
                    *sorted((user, User(pk=others[0])), key=lambda member: member.pk)
                )
                ConversationAccessService.require_unblocked(user, others[0])
        ConversationAccessService.require_participant(user, conv, lock=True)
        now = timezone.now()
        message = Message.objects.create(conversation=conv, sender=user, body=text)
        ConversationParticipant.objects.for_conversation(conv.pk).for_user(
            user
        ).advance_read_marker(now)
        Conversation.objects.filter(pk=conv.pk, updated_at__lt=now).update(
            updated_at=now
        )
        cls.invalidate_conversations([conv.pk])
        return cls._message_dict(message, sender_username=user.username)

    @classmethod
    def _message_dict(cls, message, sender_username=None):
        username = sender_username
        if username is None:
            username = getattr(message.sender, "username", None)
        return {
            "id": message.pk,
            "conversation": message.conversation_id,
            "sender": str(message.sender_id) if message.sender_id else None,
            "sender_username": username,
            "body": message.body,
            "created_at": message.created_at.isoformat()
            if message.created_at
            else None,
        }

    @classmethod
    def history(cls, user, conversation_id, limit=HISTORY_DEFAULT_LIMIT, offset=0):
        conv = ConversationAccessService.require_access(user, conversation_id)
        limit = max(1, min(int(limit or HISTORY_DEFAULT_LIMIT), HISTORY_MAX_LIMIT))
        offset = max(0, int(offset or 0))
        qs = Message.objects.for_conversation(conv.pk)
        total = qs.count()
        rows = list(qs.with_sender().newest()[offset : offset + limit])
        newest_fetched = max((row.created_at for row in rows), default=None)
        if newest_fetched is not None:
            updated = (
                ConversationParticipant.objects.for_conversation(conv.pk)
                .for_user(user)
                .advance_read_marker(newest_fetched)
            )
            if updated:
                cls._bump_lists([user.pk])
        return [cls._message_dict(row) for row in rows], total

    @classmethod
    def _member_dicts(cls, conversation_id):
        rows = (
            ConversationParticipant.objects.for_conversation(conversation_id)
            .with_user()
            .order_by("joined_at")
        )
        return [{"id": str(row.user_id), "username": row.user.username} for row in rows]

    @classmethod
    def _conversation_dict(cls, conv, members, last_message, unread_count):
        return {
            "id": conv.pk,
            "kind": conv.kind,
            "name": conv.name,
            "members": members,
            "last_message": last_message,
            "unread_count": unread_count,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
        }

    @classmethod
    def conversation_detail(cls, conversation, user):
        ConversationAccessService.require_participant(user, conversation)
        last = (
            Message.objects.for_conversation(conversation.pk)
            .with_sender()
            .newest()
            .first()
        )
        part = (
            ConversationParticipant.objects.for_conversation(conversation.pk)
            .for_user(user)
            .with_unread_count()
            .get()
        )
        return cls._conversation_dict(
            conversation,
            cls._member_dicts(conversation.pk),
            cls._message_dict(last) if last else None,
            part.unread_count,
        )

    @classmethod
    def _load_conversations(cls, user):
        participants = (
            ConversationParticipant.objects.for_user(user)
            .with_unread_count()
            .order_by("conversation_id")
        )
        unread = {row.conversation_id: row.unread_count for row in participants}
        if not unread:
            return []
        convs = list(
            Conversation.objects.filter(pk__in=unread)
            .with_last_message_id()
            .recently_active()
        )
        members = {}
        for row in ConversationParticipant.objects.filter(
            conversation_id__in=unread
        ).with_user():
            members.setdefault(row.conversation_id, []).append(
                {"id": str(row.user_id), "username": row.user.username}
            )
        last_ids = [conv.last_message_id for conv in convs if conv.last_message_id]
        last_by_conv = (
            {
                row.conversation_id: cls._message_dict(row)
                for row in Message.objects.filter(pk__in=last_ids).with_sender()
            }
            if last_ids
            else {}
        )
        return [
            cls._conversation_dict(
                conv,
                members.get(conv.pk, []),
                last_by_conv.get(conv.pk),
                unread[conv.pk],
            )
            for conv in convs
        ]

    @classmethod
    def list_conversations(cls, user):
        loaded = False

        def loader():
            nonlocal loaded
            convs = cls._load_conversations(user)
            loaded = True
            return convs

        items = cached_namespace(
            CACHE_PREFIX, f"user:{user.pk}:conversations", CONV_LIST_TTL, loader
        )
        if not loaded:
            allowed = set(
                ConversationParticipant.objects.for_user(user).values_list(
                    "conversation_id", flat=True
                )
            )
            items = [item for item in items if item["id"] in allowed]
        return copy.deepcopy(items)


PRESENCE_TTL = 120


def _presence_conns_key(user_id) -> str:
    return f"chat:{CACHE_VERSION}:presence:{user_id}:conns"


def _presence_online_key(user_id) -> str:
    return f"chat:{CACHE_VERSION}:presence:{user_id}:online"


class PresenceService:
    """Online/offline tracking with per-connection refcounts."""

    @classmethod
    def connect(cls, user) -> bool:
        conns_key, online_key = (
            _presence_conns_key(user.id),
            _presence_online_key(user.id),
        )
        try:
            conns = django_cache.incr(conns_key)
        except ValueError:
            cache_set(conns_key, 1, PRESENCE_TTL)
            conns = 1
        try:
            django_cache.touch(conns_key, PRESENCE_TTL)
        except Exception:
            pass
        became_online = conns <= 1
        if became_online:
            cache_set(online_key, True, PRESENCE_TTL)
        else:
            try:
                django_cache.touch(online_key, PRESENCE_TTL)
            except Exception:
                pass
        return became_online

    @classmethod
    def disconnect(cls, user) -> bool:
        conns_key, online_key = (
            _presence_conns_key(user.id),
            _presence_online_key(user.id),
        )
        try:
            conns = django_cache.decr(conns_key)
        except ValueError:
            conns = 0
        if conns <= 0:
            cache_delete(conns_key)
            cache_delete(online_key)
            return True
        return False

    @classmethod
    def heartbeat(cls, user) -> bool:
        online = cls.is_online(user.id)
        try:
            django_cache.touch(_presence_conns_key(user.id), PRESENCE_TTL)
            django_cache.touch(_presence_online_key(user.id), PRESENCE_TTL)
        except Exception:
            pass
        return online

    @classmethod
    def is_online(cls, user_id) -> bool:
        try:
            return cache_get(_presence_online_key(user_id)) is not None
        except Exception:
            return False

    @classmethod
    def online_map(cls, user_ids) -> dict[uuid.UUID, bool]:
        return {uuid.UUID(str(uid)): cls.is_online(uid) for uid in user_ids}

    @classmethod
    def force_offline(cls, user) -> None:
        cache_delete(_presence_conns_key(user.id))
        cache_delete(_presence_online_key(user.id))
