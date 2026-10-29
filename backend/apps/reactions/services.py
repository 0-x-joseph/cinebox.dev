from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.reactions.exceptions import InvalidVoteError
from apps.reactions.models import PostVote, Reaction
from core.cache import cache_delete, cache_get, cache_set, cached

User = get_user_model()

KIND_TO_EVENT = {
    Reaction.Kind.LIKE: EventType.LIKE,
    Reaction.Kind.DISLIKE: EventType.DISLIKE,
}


def _lock_user(user):
    User.objects.select_for_update().only("id").get(pk=user.pk)


class ReactionService:
    """Media reaction workflows; callers supply serializer-validated input."""

    @classmethod
    @transaction.atomic
    def toggle(cls, user, media, kind):
        """Create, remove an identical kind, or switch; return (state, created)."""
        _lock_user(user)
        reaction, created = Reaction.objects.select_for_update().get_or_create(
            user=user, media=media, defaults={"kind": kind}
        )
        if created:
            event_type = KIND_TO_EVENT[kind]
            properties = {"media_id": media.pk, "created": True, "changed": False}
        elif reaction.kind == kind:
            reaction.delete()
            event_type = EventType.REACTION_REMOVED
            properties = {"media_id": media.pk, "removed": True}
        else:
            reaction.kind = kind
            reaction.save(update_fields=["kind"])
            event_type = KIND_TO_EVENT[kind]
            properties = {"media_id": media.pk, "created": False, "changed": True}

        log(user, event_type, properties)
        return cls.get_state(user, media), created

    @classmethod
    def get_state(cls, user, media):
        counts = cls.get_counts(media)
        return {
            "media_id": media.pk,
            "counts": {
                "like": counts.get(Reaction.Kind.LIKE, 0),
                "dislike": counts.get(Reaction.Kind.DISLIKE, 0),
            },
            "user_reaction": cls.get_user_reaction(user, media),
        }

    @classmethod
    def get_counts(cls, media):
        rows = (
            Reaction.objects.filter(media=media)
            .values("kind")
            .annotate(count=Count("id"))
        )
        return {row["kind"]: row["count"] for row in rows}

    @classmethod
    def get_user_reaction(cls, user, media):
        return (
            Reaction.objects.filter(user=user, media=media)
            .values_list("kind", flat=True)
            .first()
        )

    @classmethod
    def get_bulk_states(cls, user, media_ids):
        """Return state in input order, including zero counts for unknown IDs."""
        counts_map = cls.get_bulk_counts(media_ids)
        user_map = cls.get_bulk_user_reactions(user, media_ids)
        return [
            {
                "media_id": media_id,
                "like_count": counts_map.get(media_id, {}).get(Reaction.Kind.LIKE, 0),
                "dislike_count": counts_map.get(media_id, {}).get(
                    Reaction.Kind.DISLIKE, 0
                ),
                "user_reaction": user_map.get(media_id),
            }
            for media_id in media_ids
        ]

    @classmethod
    def get_bulk_user_reactions(cls, user, media_ids):
        rows = Reaction.objects.filter(user=user, media_id__in=media_ids).values_list(
            "media_id", "kind"
        )
        return dict(rows)

    @classmethod
    def get_bulk_counts(cls, media_ids):
        rows = (
            Reaction.objects.filter(media_id__in=media_ids)
            .values("media_id", "kind")
            .annotate(count=Count("id"))
        )
        result = {}
        for row in rows:
            result.setdefault(row["media_id"], {})[row["kind"]] = row["count"]
        return result


CACHE_VERSION = "v1"
POST_COUNTS_TTL = 60 * 2
POST_SCORE_TTL = 60 * 2


def _post_counts_key(post_id):
    return f"react:{CACHE_VERSION}:post:{post_id}:counts"


def _post_score_key(post_id):
    return f"react:{CACHE_VERSION}:post:{post_id}:score"


class PostVoteService:
    """Reddit-style votes (+1 upvote / -1 downvote) on posts.

    Score = upvotes - downvotes, always derived from PostVote rows.
    Service writes lock the acting user, including when no vote exists yet.
    Vote changes, notification signals, and activity share one transaction.
    Caches are invalidated synchronously inside the transaction.
    """

    UPVOTE = PostVote.UPVOTE
    DOWNVOTE = PostVote.DOWNVOTE

    @classmethod
    def _validate_value(cls, value):
        # Keep the domain invariant for direct callers (also enforced by the DB).
        # HTTP input coercion and validation belong to VoteInputSerializer.
        if value not in PostVote.VoteKind.values:
            raise InvalidVoteError("Vote value must be +1 (upvote) or -1 (downvote).")

    @classmethod
    def _invalidate_post(cls, post_id):
        cache_delete(_post_counts_key(post_id))
        cache_delete(_post_score_key(post_id))
        try:
            from apps.posts.services import PostService

            PostService.invalidate_post(post_id)
        except Exception:
            pass

    @classmethod
    @transaction.atomic
    def set_vote(cls, user, post, value):
        """Set an explicit vote. Returns (vote_or_None, action).

        action is one of "created" | "switched" | "removed".
        Setting the same value twice toggles the vote off (reddit behavior).
        """
        cls._validate_value(value)
        _lock_user(user)
        vote, created = PostVote.objects.select_for_update().get_or_create(
            user=user, post=post, defaults={"value": value}
        )
        if created:
            action = "created"
        elif vote.value == value:
            vote.delete()
            vote = None
            action = "removed"
        else:
            vote.value = value
            vote.save(update_fields=["value", "updated_at"])
            action = "switched"

        if action == "removed":
            event_type = EventType.REACTION_REMOVED
            properties = {"post_id": post.id, "removed": True}
        else:
            event_type = (
                EventType.UPVOTE_POST
                if value == cls.UPVOTE
                else EventType.DOWNVOTE_POST
            )
            properties = {"post_id": post.id, "value": value, "action": action}
        log(user, event_type, properties)
        cls._invalidate_post(post.id)
        return vote, action

    @classmethod
    def upvote(cls, user, post):
        return cls.set_vote(user, post, cls.UPVOTE)

    @classmethod
    def downvote(cls, user, post):
        return cls.set_vote(user, post, cls.DOWNVOTE)

    @classmethod
    @transaction.atomic
    def remove_vote(cls, user, post) -> bool:
        _lock_user(user)
        deleted, _ = PostVote.objects.filter(user=user, post=post).delete()
        if deleted:
            log(user, EventType.REACTION_REMOVED, {"post_id": post.id})
            cls._invalidate_post(post.id)
        return deleted > 0

    @classmethod
    def get_state(cls, user, post):
        return {
            "post_id": post.pk,
            **cls.get_counts(post),
            "user_vote": cls.get_user_vote(user, post),
        }

    @classmethod
    def get_user_vote(cls, user, post):
        """Returns +1, -1, or None. Anonymous users always get None."""
        if user is None or getattr(user, "is_anonymous", False):
            return None
        vote = PostVote.objects.filter(user=user, post=post).first()
        return vote.value if vote else None

    @classmethod
    def get_bulk_user_votes(cls, user, post_ids) -> dict:
        """Returns {post_id: value} — use on list views to avoid N+1."""
        if user is None or getattr(user, "is_anonymous", False):
            return {}
        rows = PostVote.objects.filter(
            user=user, post_id__in=list(post_ids)
        ).values_list("post_id", "value")
        return dict(rows)

    @classmethod
    def _compute_counts(cls, post) -> dict:
        agg = PostVote.objects.filter(post=post).aggregate(
            upvotes=Count("id", filter=Q(value=cls.UPVOTE)),
            downvotes=Count("id", filter=Q(value=cls.DOWNVOTE)),
        )
        upvotes = agg["upvotes"] or 0
        downvotes = agg["downvotes"] or 0
        return {
            "upvotes": upvotes,
            "downvotes": downvotes,
            "score": upvotes - downvotes,
        }

    @classmethod
    def get_counts(cls, post) -> dict:
        """Returns {'upvotes': N, 'downvotes': M, 'score': N-M} (cached)."""
        post_id = post.id if hasattr(post, "id") else post

        def loader():
            return cls._compute_counts(post)

        return cached(_post_counts_key(post_id), POST_COUNTS_TTL, loader)

    @classmethod
    def get_score(cls, post) -> int:
        def loader():
            return cls._compute_counts(post)["score"]

        post_id = post.id if hasattr(post, "id") else post
        return cached(_post_score_key(post_id), POST_SCORE_TTL, loader)

    @classmethod
    def get_bulk_counts(cls, post_ids) -> dict:
        post_ids = list(post_ids)
        result = {}
        missing = []

        for pid in post_ids:
            try:
                hit = cache_get(_post_counts_key(pid))
            except Exception:
                hit = None
            if hit is not None:
                result[pid] = hit
            else:
                missing.append(pid)
        if missing:
            rows = (
                PostVote.objects.filter(post_id__in=missing)
                .values("post_id")
                .annotate(
                    upvotes=Count("id", filter=Q(value=cls.UPVOTE)),
                    downvotes=Count("id", filter=Q(value=cls.DOWNVOTE)),
                )
            )
            by_id = {row["post_id"]: row for row in rows}
            for pid in missing:
                row = by_id.get(pid, {})
                counts = {
                    "upvotes": row.get("upvotes", 0) or 0,
                    "downvotes": row.get("downvotes", 0) or 0,
                    "score": (row.get("upvotes", 0) or 0)
                    - (row.get("downvotes", 0) or 0),
                }
                result[pid] = counts
                try:
                    cache_set(_post_counts_key(pid), counts, POST_COUNTS_TTL)
                except Exception:
                    pass
        return result
