from __future__ import annotations

import math

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, F, Q

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.posts.exceptions import (
    DepthLimitExceeded,
    InvalidPostDataError,
    NotPostAuthorError,
    PostNotFound,
)
from apps.posts.models import Post
from apps.users.services import enforce_profile_content_access
from core.cache import (
    cache_bump_version,
    cache_delete,
    cache_get_version,
    cached,
    params_hash,
)

User = get_user_model()

CACHE_VERSION = "v1"
POST_DETAIL_TTL = 60 * 5
POST_THREAD_TTL = 60
POST_FEED_TTL = 60
VERSION_TTL = 60 * 60 * 24 * 30

MAX_DEPTH = 10
THREAD_NODE_LIMIT = 2000
FEED_DEFAULT_LIMIT = 20
FEED_MAX_LIMIT = 100

SORT_HOT = "hot"
SORT_TOP = "top"
SORT_NEW = "new"
SORT_CHOICES = (SORT_HOT, SORT_TOP, SORT_NEW)


def hot_score(score: int, created_at) -> float:
    """Reddit "hot" ranking: log10(max(|score|, 1)) * sign(score) + epoch/45000."""
    if score > 0:
        sign = 1
    elif score < 0:
        sign = -1
    else:
        sign = 0
    order = math.log10(max(abs(score), 1))
    epoch_seconds = created_at.timestamp()
    return round(sign * order + epoch_seconds / 45000, 7)


def _segment(post_id: int) -> str:
    return f"{post_id:08d}"


def _detail_key(post_id) -> str:
    return f"posts:{CACHE_VERSION}:post:{post_id}:detail"


def _thread_version_key(root_id) -> str:
    return f"posts:{CACHE_VERSION}:threadver:{root_id}"


def _feed_version_key(media_id) -> str:
    return f"posts:{CACHE_VERSION}:feedver:{media_id}"


def _thread_key(root_id, version) -> str:
    return f"posts:{CACHE_VERSION}:thread:{root_id}:v{version}"


def _feed_key(media_id, version, hash_value) -> str:
    return f"posts:{CACHE_VERSION}:feed:{media_id}:v{version}:{hash_value}"


class PostService:
    @classmethod
    def _invalidate_caches_now(cls, post) -> None:
        cache_delete(_detail_key(post.id))
        root_id = post.root_id or post.id
        cache_bump_version(_thread_version_key(root_id), VERSION_TTL)
        cache_bump_version(_feed_version_key(post.media_id), VERSION_TTL)

    @classmethod
    def invalidate_post(cls, post_or_id) -> None:
        """Called by PostVoteService after every vote."""
        try:
            if isinstance(post_or_id, Post):
                post = post_or_id
            else:
                post = Post.objects.only("id", "root_id", "media_id").get(pk=post_or_id)
        except Post.DoesNotExist:
            return
        cls._invalidate_caches_now(post)

    @classmethod
    def _base_dict(cls, post, counts: dict, replies_count: int) -> dict:
        if post.is_deleted:
            title, body = "", ""
        else:
            title, body = post.title, post.body
        score = counts["score"]
        return {
            "id": post.id,
            "author": post.author_id,
            "author_username": getattr(post.author, "username", None),
            "media": post.media_id,
            "parent": post.parent_id,
            "root": post.root_id,
            "path": post.path,
            "depth": post.depth,
            "title": title,
            "body": body,
            "is_deleted": post.is_deleted,
            "upvotes": counts["upvotes"],
            "downvotes": counts["downvotes"],
            "score": score,
            "hot": hot_score(score, post.created_at),
            "my_vote": None,
            "replies_count": replies_count,
            "created_at": post.created_at,
            "updated_at": post.updated_at,
        }

    @classmethod
    def _overlay_my_vote(cls, user, items: list[dict]) -> list[dict]:
        if not items or user is None or getattr(user, "is_anonymous", False):
            return items
        from apps.reactions.services import PostVoteService

        votes = PostVoteService.get_bulk_user_votes(
            user, [item["id"] for item in items]
        )
        for item in items:
            item["my_vote"] = votes.get(item["id"])
        return items

    @classmethod
    def _base_detail_cached(cls, post) -> dict:
        def loader():
            from apps.reactions.services import PostVoteService

            full = (
                Post.objects.select_related("author")
                .annotate(replies_count=Count("children", distinct=True))
                .get(pk=post.id)
            )
            counts = PostVoteService.get_counts(full)
            return cls._base_dict(full, counts, full.replies_count or 0)

        return cached(_detail_key(post.id), POST_DETAIL_TTL, loader)

    @classmethod
    @transaction.atomic
    def create_post(cls, user, media, title: str = "", body: str = "") -> Post:
        title = (title or "").strip()
        body = body or ""
        if not title:
            raise InvalidPostDataError("Top-level posts require a title.")
        post = Post.objects.create(
            author=user, media=media, title=title, body=body, path="", depth=0
        )
        post.path = _segment(post.id)
        post.root = post
        post.save(update_fields=["path", "root"])
        cls._invalidate_caches_now(post)
        log(
            user,
            EventType.POST_CREATED,
            {"post_id": post.id, "media_id": media.id},
        )
        return post

    @classmethod
    @transaction.atomic
    def reply(cls, user, parent: Post, title: str = "", body: str = "") -> Post:
        try:
            parent = Post.objects.select_for_update().get(pk=parent.pk)
        except Post.DoesNotExist:
            raise PostNotFound(f"Parent post {parent.pk} not found.")
        body = body or ""
        if not body.strip():
            raise InvalidPostDataError("Replies require a body.")
        if parent.depth + 1 > MAX_DEPTH:
            raise DepthLimitExceeded(f"Max reply depth is {MAX_DEPTH}.")
        root = parent.root or parent
        post = Post.objects.create(
            author=user,
            media=parent.media,
            parent=parent,
            root=root,
            title=(title or "").strip(),
            body=body,
            path="",
            depth=parent.depth + 1,
        )
        post.path = f"{parent.path}/{_segment(post.id)}"
        post.save(update_fields=["path"])
        # Parent's replies_count changed -> drop its detail cache too.
        cls._invalidate_caches_now(post)
        cls._invalidate_caches_now(parent)
        log(
            user,
            EventType.POST_CREATED,
            {
                "post_id": post.id,
                "parent_id": parent.id,
                "root_id": root.id,
                "media_id": parent.media_id,
            },
        )
        return post

    @classmethod
    @transaction.atomic
    def update_post(cls, user, post: Post, title=None, body=None) -> Post:
        try:
            post = Post.objects.select_for_update().get(pk=post.pk)
        except Post.DoesNotExist:
            raise PostNotFound(f"Post {post.pk} not found.")
        if post.author_id != user.id:
            raise NotPostAuthorError("Only the author can edit this post.")
        if post.is_deleted:
            raise InvalidPostDataError("Deleted posts cannot be edited.")
        updated = False
        if title is not None:
            post.title = (title or "").strip()
            updated = True
        if body is not None:
            post.body = body or ""
            updated = True
        if not updated:
            return post
        if post.parent_id is None and not post.title:
            raise InvalidPostDataError("Top-level posts require a title.")
        if post.parent_id is not None and not (post.body or "").strip():
            raise InvalidPostDataError("Replies require a body.")
        post.save(update_fields=["title", "body", "updated_at"])
        cls._invalidate_caches_now(post)
        log(user, EventType.POST_UPDATED, {"post_id": post.id})
        return post

    @classmethod
    @transaction.atomic
    def delete_post(cls, user, post: Post) -> Post:
        try:
            post = Post.objects.select_for_update().get(pk=post.pk)
        except Post.DoesNotExist:
            raise PostNotFound(f"Post {post.pk} not found.")
        if post.author_id != user.id:
            raise NotPostAuthorError("Only the author can delete this post.")
        if not post.is_deleted:
            post.is_deleted = True
            post.title = ""
            post.body = ""
            post.save(update_fields=["is_deleted", "title", "body", "updated_at"])
            cls._invalidate_caches_now(post)
            log(user, EventType.POST_DELETED, {"post_id": post.id})
        return post

    @classmethod
    def get_post(cls, post_id) -> Post:
        try:
            return Post.objects.select_related("author", "media").get(pk=post_id)
        except Post.DoesNotExist:
            raise PostNotFound(f"Post {post_id} not found.")

    @classmethod
    def detail(cls, post: Post, user=None) -> dict:
        data = dict(cls._base_detail_cached(post))
        cls._overlay_my_vote(user, [data])
        return data

    @classmethod
    def _annotated(cls, qs):
        # distinct=True: votes and children are two reverse joins in one
        # query — without distinct the counts would multiply each other.
        return qs.annotate(
            upvotes=Count("votes", filter=Q(votes__value=1), distinct=True),
            downvotes=Count("votes", filter=Q(votes__value=-1), distinct=True),
            replies_count=Count("children", distinct=True),
        )

    @classmethod
    def thread(cls, root_post: Post, user=None) -> list[dict]:
        """Whole thread (root + descendants) as a flat path-ordered list."""
        root_id = root_post.root_id or root_post.id

        def loader():
            nodes = cls._annotated(
                Post.objects.select_related("author").filter(
                    Q(pk=root_id) | Q(root_id=root_id)
                )
            ).order_by("path")[:THREAD_NODE_LIMIT]
            items = []
            for node in nodes:
                counts = {
                    "upvotes": node.upvotes or 0,
                    "downvotes": node.downvotes or 0,
                    "score": (node.upvotes or 0) - (node.downvotes or 0),
                }
                items.append(cls._base_dict(node, counts, node.replies_count or 0))
            return items

        version = cache_get_version(_thread_version_key(root_id))
        items = cached(_thread_key(root_id, version), POST_THREAD_TTL, loader)
        items = [dict(item) for item in items]
        return cls._overlay_my_vote(user, items)

    @classmethod
    def _top_level_base(cls, media) -> object:
        return cls._annotated(
            Post.objects.select_related("author").filter(
                media=media, parent__isnull=True
            )
        )

    @classmethod
    def feed(
        cls, media, sort: str = SORT_HOT, limit: int = 20, offset: int = 0, user=None
    ) -> tuple[list[dict], int]:
        """Top-level posts of a media ordered by sort. Returns (items, total)."""
        if sort not in SORT_CHOICES:
            sort = SORT_HOT
        limit = max(1, min(int(limit or FEED_DEFAULT_LIMIT), FEED_MAX_LIMIT))
        offset = max(0, int(offset or 0))

        base_qs = cls._top_level_base(media)
        total = base_qs.count()

        version = cache_get_version(_feed_version_key(media.id))
        key = _feed_key(
            media.id,
            version,
            params_hash({"sort": sort, "limit": limit, "offset": offset}),
        )

        def loader():
            if sort == SORT_NEW:
                rows = list(base_qs.order_by("-created_at")[offset : offset + limit])
                return [cls._row_to_base(row) for row in rows]
            if sort == SORT_TOP:
                rows = list(
                    base_qs.annotate(score=F("upvotes") - F("downvotes")).order_by(
                        "-score", "-created_at"
                    )[offset : offset + limit]
                )
                return [cls._row_to_base(row) for row in rows]
            # hot: score in DB, hot formula in Python over the media's
            # top-level posts (media-scoped, bounded by THREAD_NODE_LIMIT).
            rows = list(
                base_qs.annotate(score=F("upvotes") - F("downvotes")).order_by(
                    "-score", "-created_at"
                )[:THREAD_NODE_LIMIT]
            )
            scored = [(hot_score(row.score or 0, row.created_at), row) for row in rows]
            scored.sort(key=lambda pair: pair[0], reverse=True)
            page = [row for _, row in scored[offset : offset + limit]]
            return [cls._row_to_base(row) for row in page]

        items = cached(key, POST_FEED_TTL, loader)
        items = [dict(item) for item in items]
        return cls._overlay_my_vote(user, items), total

    @classmethod
    def _row_to_base(cls, row) -> dict:
        counts = {
            "upvotes": row.upvotes or 0,
            "downvotes": row.downvotes or 0,
            "score": (row.upvotes or 0) - (row.downvotes or 0),
        }
        return cls._base_dict(row, counts, row.replies_count or 0)

    @classmethod
    def list_by_author(
        cls, author, limit: int = 20, offset: int = 0, user=None
    ) -> tuple[list[dict], int]:
        """Posts by an author, newest first. Uncached (always fresh)."""
        limit = max(1, min(int(limit or FEED_DEFAULT_LIMIT), FEED_MAX_LIMIT))
        offset = max(0, int(offset or 0))
        qs = cls._annotated(
            Post.objects.select_related("author").filter(author=author)
        ).order_by("-created_at")
        total = qs.count()
        items = [cls._row_to_base(row) for row in qs[offset : offset + limit]]
        return cls._overlay_my_vote(user, items), total

    @classmethod
    def list_movies_by_author(
        cls, author, *, limit=10, offset=0, viewer=None, include_tv=False
    ):
        """Movie comments/replies, optionally including TV, newest first."""
        enforce_profile_content_access(author, viewer)
        media_types = ("movie", "tv") if include_tv else ("movie",)
        qs = cls._annotated(
            Post.objects.select_related("author", "media").filter(
                author=author, media__media_type__in=media_types, is_deleted=False
            )
        ).order_by("-created_at", "-pk")
        total = qs.count()
        items = []
        for row in qs[offset : offset + limit]:
            item = cls._row_to_base(row)
            item.update(
                media_title=row.media.title,
                media_poster=row.media.poster_path,
                media_year=(
                    row.media.release_date.year if row.media.release_date else None
                ),
                tmdb_id=row.media.tmdb_id,
            )
            items.append(item)
        return cls._overlay_my_vote(viewer, items), total
