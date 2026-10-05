from django.contrib.auth import get_user_model

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount, SocialToken

from apps.activity.models import Activity
from apps.chat.models import Conversation, Message
from apps.notifications.models import Notification
from apps.posts.models import Post
from apps.preferences.models import MediaPreference
from apps.reactions.models import PostVote, Reaction
from apps.social.models import Block, Follow
from apps.watchlists.models import Watchlist

from dj_rest_auth.mfa.models import Authenticator

User = get_user_model()

EXTRA_DATA_ALLOWLIST = ("picture", "avatar_url", "image_url", "logo_url")


def _dt(value):
    return value.isoformat() if value else None


def _collect_profile(user):
    return {
        "id": str(user.pk),
        "username": user.username,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "display_name": user.display_name,
        "bio": user.bio,
        "date_of_birth": user.date_of_birth.isoformat() if user.date_of_birth else None,
        "language": user.language,
        "timezone": user.timezone,
        "is_private": user.is_private,
        "is_verified": user.is_email_verified,
        "avatar": user.avatar,
        "date_joined": _dt(user.date_joined),
        "last_login": _dt(user.last_login),
        "last_active": _dt(user.last_active),
        "created_at": _dt(user.created_at),
        "updated_at": _dt(user.updated_at),
    }


def _collect_emails(user):
    return [
        {
            "email": a.email,
            "verified": a.verified,
            "primary": a.primary,
        }
        for a in EmailAddress.objects.filter(user=user).order_by("email")
    ]


def _collect_social_accounts(user):
    accounts = []
    for account in SocialAccount.objects.filter(user=user).order_by("provider"):
        accounts.append(
            {
                "provider": account.provider,
                "uid": account.uid,
                "last_login": _dt(account.last_login),
                "date_joined": _dt(account.date_joined),
                "provider_profile": {
                    k: v
                    for k, v in (account.extra_data or {}).items()
                    if k in EXTRA_DATA_ALLOWLIST
                },
            }
        )
    return accounts


def _collect_mfa(user):
    """Authenticator rows exist to *verify* a second factor, never to export it."""
    out = []
    for auth in Authenticator.objects.filter(user=user).order_by("created_at"):
        data = auth.data or {}
        out.append(
            {
                "method": auth.type,
                "name": data.get("name"),
                "created_at": _dt(auth.created_at),
                "last_used_at": _dt(auth.last_used_at),
            }
        )
    return out


def _collect_activity(user):
    return [
        {
            "type": a.event_type,
            "timestamp": _dt(a.timestamp),
            "session_id": a.session,
            "properties": a.properties,
            "context": a.context,
        }
        for a in Activity.objects.filter(user=user).order_by("timestamp")
    ]


def _collect_posts(user):
    out = []
    for post in Post.objects.filter(author=user).order_by("created_at"):
        out.append(
            {
                "id": str(post.pk),
                "title": post.title,
                "body": None if post.is_deleted else post.body,
                "is_deleted": post.is_deleted,
                "media_id": post.media_id,
                "created_at": _dt(post.created_at),
                "updated_at": _dt(post.updated_at),
            }
        )
    return out


def _collect_messages(user):
    """Conversations the user is in, but only the messages they wrote."""
    conversations = Conversation.objects.filter(participants__user=user).distinct()
    conv_ids = list(conversations.values_list("id", flat=True))
    by_conversation = {}
    for message in Message.objects.filter(
        sender=user, conversation_id__in=conv_ids
    ).order_by("created_at"):
        by_conversation.setdefault(message.conversation_id, []).append(
            {
                "id": str(message.pk),
                "conversation_id": str(message.conversation_id),
                "body": message.body,
                "created_at": _dt(message.created_at),
                "edited_at": _dt(message.edited_at),
            }
        )

    out = []
    for conversation in conversations.order_by("created_at"):
        out.append(
            {
                "id": str(conversation.pk),
                "name": conversation.name,
                "kind": conversation.kind,
                "created_at": _dt(conversation.created_at),
                "created_by_me": conversation.created_by_id == user.pk,
                "messages": by_conversation.get(conversation.pk, []),
            }
        )
    return out


def _collect_notifications(user):
    return [
        {
            "id": str(n.pk),
            "type": n.event_type,
            "read": n.read,
            "timestamp": _dt(n.timestamp),
            "from_user": n.actor.username if n.actor_id else None,
        }
        for n in Notification.objects.filter(recipient=user).order_by("timestamp")
    ]


def _collect_social_graph(user):
    return {
        "following": [
            {"username": f.following.username, "created_at": _dt(f.created_at)}
            for f in Follow.objects.filter(follower=user).select_related("following")
        ],
        "followers": [
            {"username": f.follower.username, "created_at": _dt(f.created_at)}
            for f in Follow.objects.filter(following=user).select_related("follower")
        ],
        "blocked": [
            {
                "username": b.blocked.username,
                "created_at": _dt(b.created_at),
            }
            for b in Block.objects.filter(blocker=user).select_related("blocked")
        ],
        "blocked_by": [
            {"username": b.blocker.username, "created_at": _dt(b.created_at)}
            for b in Block.objects.filter(blocked=user).select_related("blocker")
        ],
    }


def _collect_watchlists(user):
    out = []
    for watchlist in Watchlist.objects.filter(user=user).prefetch_related("items"):
        out.append(
            {
                "id": str(watchlist.pk),
                "name": watchlist.name,
                "description": watchlist.description,
                "visibility": watchlist.visibility,
                "is_default": watchlist.is_default,
                "created_at": _dt(watchlist.created_at),
                "items": [
                    {
                        "media_id": item.media_id,
                        "status": item.status,
                        "added_at": _dt(item.added_at),
                    }
                    for item in watchlist.items.all()
                ],
            }
        )
    return out


def _collect_preferences(user):
    return [
        {
            "media_id": p.media_id,
            "rate": p.rate,
            "created_at": _dt(p.created_at),
            "updated_at": _dt(p.updated_at),
        }
        for p in MediaPreference.objects.filter(user=user).order_by("media_id")
    ]


def _collect_reactions(user):
    return {
        "reactions": [
            {
                "kind": r.kind,
                "media_id": r.media_id,
                "created_at": _dt(r.created_at),
            }
            for r in Reaction.objects.filter(user=user).order_by("created_at")
        ],
        "votes": [
            {
                "post_id": str(v.post_id),
                "value": v.value,
                "created_at": _dt(v.created_at),
                "updated_at": _dt(v.updated_at),
            }
            for v in PostVote.objects.filter(user=user).order_by("created_at")
        ],
    }


def collect_user_data(user) -> dict:
    """Assemble the full export payload for ``user``."""
    social_tokens = SocialToken.objects.filter(account__user=user).count()
    return {
        "profile": _collect_profile(user),
        "emails": _collect_emails(user),
        "connected_accounts": _collect_social_accounts(user),
        "linked_login_count": social_tokens,
        "two_factor_devices": _collect_mfa(user),
        "activity": _collect_activity(user),
        "posts": _collect_posts(user),
        "messages": _collect_messages(user),
        "notifications": _collect_notifications(user),
        "connections": _collect_social_graph(user),
        "watchlists": _collect_watchlists(user),
        "preferences": _collect_preferences(user),
        "reactions": _collect_reactions(user),
    }
