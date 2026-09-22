from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, Q

from core.cache import cache_delete, cached

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.reactions.exceptions import InvalidVoteError
from apps.reactions.models import PostVote, Reaction

User = get_user_model()

KIND_TO_EVENT = {
    Reaction.Kind.LIKE: EventType.LIKE,
    Reaction.Kind.DISLIKE: EventType.DISLIKE,
}


def react(user, media, kind):
    """
    Toggle-style reaction for a user on a media.

    Returns (reaction, created, changed):
      - No existing reaction       → creates one        → (obj, True, False)
      - Same kind exists           → removes it (toggle) → (None, False, True)
      - Different kind exists      → switches kind       → (obj, False, True)
    """
    existing = Reaction.objects.filter(user=user, media=media).first()

    if existing is None:
        reaction = Reaction.objects.create(user=user, media=media, kind=kind)
        log(
            user,
            KIND_TO_EVENT[kind],
            {"media_id": media.pk, "created": True, "changed": False},
        )
        return reaction, True, False

    if existing.kind == kind:
        existing.delete()
        log(
            user,
            EventType.REACTION_REMOVED,
            {"media_id": media.pk, "removed": True},
        )
        return None, False, True

    existing.kind = kind
    existing.save(update_fields=["kind"])
    log(
        user,
        KIND_TO_EVENT[kind],
        {"media_id": media.pk, "created": False, "changed": True},
    )
    return existing, False, True


def get_reaction_counts(media):
    """Returns {'like': 42, 'dislike': 3} for a given media."""
    rows = (
        Reaction.objects.filter(media=media).values("kind").annotate(count=Count("id"))
    )
    return {row["kind"]: row["count"] for row in rows}


def get_user_reaction(user, media):
    """Returns 'like', 'dislike', or None."""
    reaction = Reaction.objects.filter(user=user, media=media).first()
    return reaction.kind if reaction else None


def get_bulk_user_reactions(user, media_ids):
    """Returns {media_id: kind} — use on list views to avoid N+1."""
    rows = Reaction.objects.filter(user=user, media_id__in=media_ids).values_list(
        "media_id", "kind"
    )
    return dict(rows)


def get_bulk_reaction_counts(media_ids):
    """Returns {media_id: {'like': N, 'dislike': M}} — use on list views."""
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
    All writes are atomic (select_for_update + unique constraint) so
    concurrent votes cannot double-count. Caches are invalidated
    synchronously inside the transaction (same pattern as preferences).
    """

    UPVOTE = PostVote.UPVOTE
    DOWNVOTE = PostVote.DOWNVOTE

    @classmethod
    def _validate_value(cls, value):
        if value not in (cls.UPVOTE, cls.DOWNVOTE):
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

        action is one of "created" | "switched" | "removed" | "noop".
        Setting the same value twice toggles the vote off (reddit behavior).
        """
        cls._validate_value(value)
        existing = (
            PostVote.objects.select_for_update()
            .filter(user=user, post=post)
            .first()
        )
        if existing is None:
            try:
                vote = PostVote.objects.create(user=user, post=post, value=value)
            except IntegrityError:
                # Lost a race with a concurrent insert: re-read under lock.
                existing = (
                    PostVote.objects.select_for_update()
                    .filter(user=user, post=post)
                    .first()
                )
                if existing is None:
                    raise
                return cls.set_vote(user, post, value)
            cls._invalidate_post(post.id)
            log(
                user,
                (
                    EventType.UPVOTE_COMMENT
                    if value == cls.UPVOTE
                    else EventType.DOWNVOTE_COMMENT
                ),
                {"post_id": post.id, "value": value, "action": "created"},
            )
            return vote, "created"

        if existing.value == value:
            existing.delete()
            cls._invalidate_post(post.id)
            log(
                user,
                EventType.REACTION_REMOVED,
                {"post_id": post.id, "removed": True},
            )
            return None, "removed"

        existing.value = value
        existing.save(update_fields=["value", "updated_at"])
        cls._invalidate_post(post.id)
        log(
            user,
            (
                EventType.UPVOTE_COMMENT
                if value == cls.UPVOTE
                else EventType.DOWNVOTE_COMMENT
            ),
            {"post_id": post.id, "value": value, "action": "switched"},
        )
        return existing, "switched"

    @classmethod
    @transaction.atomic
    def upvote(cls, user, post):
        return cls.set_vote(user, post, cls.UPVOTE)

    @classmethod
    @transaction.atomic
    def downvote(cls, user, post):
        return cls.set_vote(user, post, cls.DOWNVOTE)

    @classmethod
    @transaction.atomic
    def remove_vote(cls, user, post) -> bool:
        deleted, _ = PostVote.objects.filter(user=user, post=post).delete()
        if deleted:
            cls._invalidate_post(post.id)
            log(user, EventType.REACTION_REMOVED, {"post_id": post.id})
        return deleted > 0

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
        return {"upvotes": upvotes, "downvotes": downvotes, "score": upvotes - downvotes}

    @classmethod
    def get_counts(cls, post) -> dict:
        """Returns {'upvotes': N, 'downvotes': M, 'score': N-M} (cached)."""
        post_id = post.id if hasattr(post, "id") else post

        def loader():
            return cls._compute_counts(post)

        return cached(_post_counts_key(post_id), POST_COUNTS_TTL, loader)

    @classmethod
    def get_score(cls, post) -> int:
        """Returns upvotes - downvotes (cached)."""

        def loader():
            return cls._compute_counts(post)["score"]

        post_id = post.id if hasattr(post, "id") else post
        return cached(_post_score_key(post_id), POST_SCORE_TTL, loader)

    @classmethod
    def get_bulk_counts(cls, post_ids) -> dict:
        """Returns {post_id: {'upvotes': N, 'downvotes': M, 'score': S}}.

        Mixes cache + single aggregate query for misses.
        """
        post_ids = list(post_ids)
        result = {}
        missing = []
        # NOTE: core.cache has no multi-get, so do per-key reads then one
        # aggregate query for whatever missed.
        from core.cache import cache_get, cache_set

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
