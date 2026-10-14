from __future__ import annotations

import uuid
from datetime import datetime
from datetime import timezone as dt_timezone

from django.contrib.auth import get_user_model
from django.core.cache import cache as django_cache
from django.db import transaction
from django.db.models import (
    Count,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Value,
)
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.chat.exceptions import (
    BlockedUserError,
    ConversationNotFound,
    InvalidConversationError,
    InvalidMessageError,
    NotParticipantError,
)
from apps.chat.models import Conversation, ConversationParticipant, Message
from core.cache import (
    cache_bump_version,
    cache_delete,
    cache_get,
    cache_get_version,
    cache_set,
    cached,
    params_hash,
)

User = get_user_model()

CACHE_VERSION = "v1"
PARTICIPANTS_TTL = 60 * 5
HISTORY_TTL = 60
CONV_LIST_TTL = 30
VERSION_TTL = 60 * 60 * 24 * 30
PRESENCE_TTL = 120

MAX_BODY_LENGTH = 2000
HISTORY_DEFAULT_LIMIT = 30
HISTORY_MAX_LIMIT = 100
UNREAD_FLOOR = datetime(1970, 1, 1, tzinfo=dt_timezone.utc)


def _participants_key(conversation_id) -> str:
    return f"chat:{CACHE_VERSION}:conv:{conversation_id}:participants"


def _hist_version_key(conversation_id) -> str:
    return f"chat:{CACHE_VERSION}:conv:{conversation_id}:histver"


def _history_key(conversation_id, version, hash_value) -> str:
    return f"chat:{CACHE_VERSION}:conv:{conversation_id}:hv{version}:{hash_value}"


def _list_version_key(user_id) -> str:
    return f"chat:{CACHE_VERSION}:user:{user_id}:listver"


def _list_key(user_id, version, hash_value) -> str:
    return f"chat:{CACHE_VERSION}:user:{user_id}:lv{version}:{hash_value}"


def _presence_conns_key(user_id) -> str:
    return f"chat:{CACHE_VERSION}:presence:{user_id}:conns"


def _presence_online_key(user_id) -> str:
    return f"chat:{CACHE_VERSION}:presence:{user_id}:online"


class ConversationAccessService:
    @classmethod
    def participant_ids(cls, conversation) -> list[uuid.UUID]:
        conv_id = (
            conversation.id if isinstance(conversation, Conversation) else conversation
        )

        def loader():
            return sorted(
                ConversationParticipant.objects.filter(
                    conversation_id=conv_id
                ).values_list("user_id", flat=True)
            )

        return cached(_participants_key(conv_id), PARTICIPANTS_TTL, loader)

    @classmethod
    def invalidate(cls, conversation) -> None:
        conv_id = (
            conversation.id if isinstance(conversation, Conversation) else conversation
        )
        cache_delete(_participants_key(conv_id))

    @classmethod
    def is_participant(cls, user, conversation) -> bool:
        if user is None or getattr(user, "is_anonymous", False):
            return False
        return user.id in cls.participant_ids(conversation)

    @classmethod
    def require_participant(cls, user, conversation) -> None:
        if not cls.is_participant(user, conversation):
            raise NotParticipantError("You are not a participant of this conversation.")


class ChatService:
    @classmethod
    def get_conversation(cls, conversation_id) -> Conversation:
        try:
            return Conversation.objects.get(pk=conversation_id)
        except Conversation.DoesNotExist:
            raise ConversationNotFound(f"Conversation {conversation_id} not found.")

    @classmethod
    def _bump_history(cls, conversation_id) -> None:
        cache_bump_version(_hist_version_key(conversation_id), VERSION_TTL)

    @classmethod
    def _bump_lists(cls, user_ids) -> None:
        for uid in user_ids:
            cache_bump_version(_list_version_key(uid), VERSION_TTL)

    @classmethod
    def _blocked_or_raise(cls, user, other_user_id) -> None:
        # Imported here: social doesn't import chat, but keep the
        # dependency one-directional and lazy anyway.
        from apps.social.services.block import BlockService

        other = User(id=other_user_id)
        if BlockService.is_blocked(user, other):
            raise BlockedUserError("Messaging is not allowed between these users.")

    @classmethod
    def _direct_other_id(cls, conversation_id, user_id):
        ids = ConversationAccessService.participant_ids(conversation_id)
        others = [i for i in ids if i != user_id]
        return others[0] if len(others) == 1 and len(ids) == 2 else None

    @classmethod
    @transaction.atomic
    def create_direct(cls, user, other_user) -> tuple[Conversation, bool]:
        if user.id == other_user.id:
            raise InvalidConversationError(
                "Cannot create a direct conversation with yourself."
            )
        cls._blocked_or_raise(user, other_user.id)

        list(
            User.objects.filter(id__in=sorted([user.id, other_user.id]))
            .order_by("id")
            .select_for_update()
            .values_list("id", flat=True)
        )

        existing = (
            Conversation.objects.filter(
                kind=Conversation.Kind.DIRECT,
                participants__user=user,
            )
            .filter(participants__user=other_user)
            .distinct()
        )
        for conv in existing:
            if ConversationAccessService.participant_ids(conv) == sorted(
                [user.id, other_user.id]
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
        ConversationAccessService.invalidate(conv.id)
        cls._bump_lists([user.id, other_user.id])
        return conv, True

    @classmethod
    @transaction.atomic
    def create_group(cls, user, name: str, member_ids: list[uuid.UUID]) -> Conversation:
        name = (name or "").strip()
        if not name:
            raise InvalidConversationError("Group conversations require a name.")
        unique_ids = sorted({uuid.UUID(str(i)) for i in (member_ids or [])} - {user.id})
        if not unique_ids:
            raise InvalidConversationError(
                "Group conversations require at least one other member."
            )
        members = list(User.objects.filter(id__in=unique_ids))
        if len(members) != len(unique_ids):
            found = {u.id for u in members}
            missing = sorted(set(unique_ids) - found)
            raise InvalidConversationError(f"Users not found: {missing}.")

        conv = Conversation.objects.create(
            kind=Conversation.Kind.GROUP, name=name[:255], created_by=user
        )
        ConversationParticipant.objects.bulk_create(
            [ConversationParticipant(conversation=conv, user=user)]
            + [ConversationParticipant(conversation=conv, user=m) for m in members]
        )
        ConversationAccessService.invalidate(conv.id)
        cls._bump_lists([user.id] + unique_ids)
        return conv

    @classmethod
    def _validate_body(cls, body) -> str:
        text = (body or "").strip()
        if not text:
            raise InvalidMessageError("Message body must not be empty.")
        if len(text) > MAX_BODY_LENGTH:
            raise InvalidMessageError(
                f"Message body must be at most {MAX_BODY_LENGTH} characters."
            )
        return text

    @classmethod
    @transaction.atomic
    def send_message(cls, user, conversation_id, body) -> dict:
        text = cls._validate_body(body)
        conv = cls.get_conversation(conversation_id)
        ConversationAccessService.require_participant(user, conv)

        if conv.kind == Conversation.Kind.DIRECT:
            other_id = cls._direct_other_id(conv.id, user.id)
            if other_id is not None:
                cls._blocked_or_raise(user, other_id)

        now = timezone.now()
        message = Message.objects.create(conversation=conv, sender=user, body=text)
        # Sender has trivially read their own message; bump recency.
        ConversationParticipant.objects.filter(conversation=conv, user=user).update(
            last_read_at=now
        )
        Conversation.objects.filter(pk=conv.pk).update(updated_at=now)

        cls._bump_history(conv.id)
        cls._bump_lists(ConversationAccessService.participant_ids(conv.id))
        return cls._message_dict(message, sender_username=user.username)

    @classmethod
    def _message_dict(cls, message, sender_username=None) -> dict:
        username = sender_username
        if username is None:
            username = getattr(message.sender, "username", None)
        created = message.created_at
        return {
            "id": message.id,
            "conversation": message.conversation_id,
            "sender": str(message.sender_id) if message.sender_id else None,
            "sender_username": username,
            "body": message.body,
            "created_at": created.isoformat() if created else None,
        }

    @classmethod
    def history(
        cls, user, conversation_id, limit: int = HISTORY_DEFAULT_LIMIT, offset: int = 0
    ) -> tuple[list[dict], int]:
        conv = cls.get_conversation(conversation_id)
        ConversationAccessService.require_participant(user, conv)
        limit = max(1, min(int(limit or HISTORY_DEFAULT_LIMIT), HISTORY_MAX_LIMIT))
        offset = max(0, int(offset or 0))

        total = Message.objects.filter(conversation=conv).count()
        version = cache_get_version(_hist_version_key(conv.id))
        key = _history_key(
            conv.id, version, params_hash({"limit": limit, "offset": offset})
        )

        def loader():
            rows = (
                Message.objects.select_related("sender")
                .filter(conversation=conv)
                .order_by("-id")[offset : offset + limit]
            )
            return [cls._message_dict(m) for m in rows]

        items = [dict(i) for i in cached(key, HISTORY_TTL, loader)]

        newest_fetched = max(
            (parse_datetime(i["created_at"]) for i in items if i.get("created_at")),
            default=None,
        )
        if newest_fetched is not None:
            updated = (
                ConversationParticipant.objects.filter(conversation=conv, user=user)
                .filter(
                    Q(last_read_at__isnull=True) | Q(last_read_at__lt=newest_fetched)
                )
                .update(last_read_at=newest_fetched)
            )
            if updated:
                cache_bump_version(_list_version_key(user.id), VERSION_TTL)
        return items, total

    @classmethod
    def _member_dicts(cls, conversation_id) -> list[dict]:
        rows = (
            ConversationParticipant.objects.select_related("user")
            .filter(conversation_id=conversation_id)
            .order_by("joined_at")
        )
        return [{"id": str(r.user_id), "username": r.user.username} for r in rows]

    @classmethod
    def _last_message_dict(cls, conversation_id) -> dict | None:
        last = (
            Message.objects.select_related("sender")
            .filter(conversation_id=conversation_id)
            .order_by("-id")
            .first()
        )
        return cls._message_dict(last) if last else None

    @classmethod
    def _unread_count(cls, user_id, conversation_id) -> int:
        try:
            part = ConversationParticipant.objects.get(
                conversation_id=conversation_id, user_id=user_id
            )
        except ConversationParticipant.DoesNotExist:
            return 0
        qs = Message.objects.filter(conversation_id=conversation_id).exclude(
            sender_id=user_id
        )
        if part.last_read_at is not None:
            qs = qs.filter(created_at__gt=part.last_read_at)
        return qs.count()

    @classmethod
    def conversation_detail(cls, conversation, user) -> dict:
        ConversationAccessService.require_participant(user, conversation)
        return {
            "id": conversation.id,
            "kind": conversation.kind,
            "name": conversation.name,
            "members": cls._member_dicts(conversation.id),
            "last_message": cls._last_message_dict(conversation.id),
            "unread_count": cls._unread_count(user.id, conversation.id),
            "created_at": (
                conversation.created_at.isoformat() if conversation.created_at else None
            ),
            "updated_at": (
                conversation.updated_at.isoformat() if conversation.updated_at else None
            ),
        }

    @classmethod
    def _unread_by_conversation(cls, user) -> dict:
        """{conversation_id: unread_count} for every conversation of `user`.

        Driven from the participant row so the read marker and the message
        count correlate to the *same* conversation (a nested OuterRef inside
        another subquery would resolve against the wrong table).
        """
        unread = (
            Message.objects.filter(conversation_id=OuterRef("conversation_id"))
            .exclude(sender=user)
            .filter(
                created_at__gt=Coalesce(OuterRef("last_read_at"), Value(UNREAD_FLOOR))
            )
            .order_by()
            .values("conversation_id")
            .annotate(total=Count("id"))
            .values("total")[:1]
        )
        rows = (
            ConversationParticipant.objects.filter(user=user)
            .annotate(
                unread_count=Coalesce(
                    Subquery(unread, output_field=IntegerField()), Value(0)
                )
            )
            .order_by("conversation_id")
        )
        return {r.conversation_id: r.unread_count for r in rows}

    @classmethod
    def list_conversations(cls, user) -> list[dict]:
        version = cache_get_version(_list_version_key(user.id))
        key = _list_key(user.id, version, params_hash({}))

        def loader():
            unread = cls._unread_by_conversation(user)
            conv_ids = list(unread)
            if not conv_ids:
                return []

            last_message_id = (
                Message.objects.filter(conversation=OuterRef("pk"))
                .order_by("-id")
                .values("id")[:1]
            )
            convs = list(
                Conversation.objects.filter(id__in=conv_ids)
                .annotate(last_message_id=Subquery(last_message_id))
                .order_by("-updated_at")
            )

            members = {}
            for part in ConversationParticipant.objects.select_related("user").filter(
                conversation_id__in=conv_ids
            ):
                members.setdefault(part.conversation_id, []).append(
                    {"id": str(part.user_id), "username": part.user.username}
                )

            last_by_conv = {}
            last_ids = [c.last_message_id for c in convs if c.last_message_id]
            if last_ids:
                rows = Message.objects.filter(id__in=last_ids).select_related("sender")
                last_by_conv = {m.conversation_id: cls._message_dict(m) for m in rows}

            return [
                {
                    "id": conv.id,
                    "kind": conv.kind,
                    "name": conv.name,
                    "members": members.get(conv.id, []),
                    "last_message": last_by_conv.get(conv.id),
                    "unread_count": unread.get(conv.id, 0),
                    "created_at": (
                        conv.created_at.isoformat() if conv.created_at else None
                    ),
                    "updated_at": (
                        conv.updated_at.isoformat() if conv.updated_at else None
                    ),
                }
                for conv in convs
            ]

        return [dict(i) for i in cached(key, CONV_LIST_TTL, loader)]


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
