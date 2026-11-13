import math

from django.db import transaction

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.notifications.services import NotificationService
from apps.posts.exceptions import (
    DepthLimitExceeded,
    InvalidPostDataError,
    NotPostAuthorError,
    PostNotFound,
)
from apps.posts.models import Post
from apps.users.services import UserService
from core.cache import CACHE_VERSION, cached_namespace, invalidate_namespaces

CACHE_PREFIX = f"posts:{CACHE_VERSION}"
POST_DETAIL_TTL = 60 * 5
POST_THREAD_TTL = 60
POST_FEED_TTL = 60
NAMESPACE_TTL = 60 * 60 * 24 * 30

MAX_DEPTH = 10
THREAD_NODE_LIMIT = 2000
FEED_DEFAULT_LIMIT = 20
FEED_MAX_LIMIT = 100

SORT_HOT = "hot"
SORT_TOP = "top"
SORT_NEW = "new"
SORT_CHOICES = (SORT_HOT, SORT_TOP, SORT_NEW)


def hot_score(score, created_at):
    sign = 1 if score > 0 else -1 if score < 0 else 0
    return round(
        sign * math.log10(max(abs(score), 1)) + created_at.timestamp() / 45000, 7
    )


def _pagination(limit, offset):
    return (
        max(1, min(int(limit or FEED_DEFAULT_LIMIT), FEED_MAX_LIMIT)),
        max(0, int(offset or 0)),
    )


def _segment(post_id):
    return f"{post_id:08d}"


class PostService:
    @classmethod
    def _payload(cls, post):
        upvotes, downvotes = post.upvotes or 0, post.downvotes or 0
        score = upvotes - downvotes
        return {
            "id": post.pk,
            "author": post.author_id,
            "author_username": getattr(post.author, "username", None),
            "media": post.media_id,
            "parent": post.parent_id,
            "root": post.root_id,
            "path": post.path,
            "depth": post.depth,
            "title": "" if post.is_deleted else post.title,
            "body": "" if post.is_deleted else post.body,
            "is_deleted": post.is_deleted,
            "upvotes": upvotes,
            "downvotes": downvotes,
            "score": score,
            "hot": hot_score(score, post.created_at),
            "my_vote": None,
            "replies_count": post.replies_count or 0,
            "created_at": post.created_at,
            "updated_at": post.updated_at,
        }

    @classmethod
    def _personalize(cls, items, user):
        items = [dict(item) for item in items]
        if items and user is not None and not getattr(user, "is_anonymous", False):
            from apps.reactions.services import PostVoteService

            votes = PostVoteService.get_bulk_user_votes(
                user, [item["id"] for item in items]
            )
            for item in items:
                item["my_vote"] = votes.get(item["id"])
        return items

    @classmethod
    def _feed_page(cls, qs, sort, limit, offset):
        if sort == SORT_NEW:
            rows = qs.with_counts().newest()[offset : offset + limit]
        elif sort == SORT_TOP:
            rows = qs.top_ranked()[offset : offset + limit]
        else:
            candidates = list(qs.top_ranked()[:THREAD_NODE_LIMIT])
            candidates.sort(
                key=lambda row: hot_score(row.score or 0, row.created_at), reverse=True
            )
            rows = candidates[offset : offset + limit]
        return [cls._payload(row) for row in rows]

    @classmethod
    def _invalidate_posts(cls, *posts):
        scopes = []
        for post in posts:
            scopes.extend(
                (
                    f"post:{post.pk}",
                    f"thread:{post.root_id or post.pk}",
                    f"feed:{post.media_id}",
                )
            )
        invalidate_namespaces(CACHE_PREFIX, scopes, NAMESPACE_TTL)

    @classmethod
    def invalidate_post(cls, post_or_id):
        if isinstance(post_or_id, Post):
            post = post_or_id
        else:
            post = (
                Post.objects.only("id", "root_id", "media_id")
                .filter(pk=post_or_id)
                .first()
            )
        if post is not None:
            cls._invalidate_posts(post)

    @classmethod
    @transaction.atomic
    def create_post(cls, user, media, title="", body=""):
        title = (title or "").strip()
        if not title:
            raise InvalidPostDataError("Top-level posts require a title.")
        post = Post.objects.create(
            author=user, media=media, title=title, body=body or "", path="", depth=0
        )
        post.path = _segment(post.pk)
        post.root = post
        post.save(update_fields=["path", "root"])
        cls._invalidate_posts(post)
        log(user, EventType.POST_CREATED, {"post_id": post.pk, "media_id": media.pk})
        return post

    @classmethod
    @transaction.atomic
    def reply(cls, user, parent, title="", body=""):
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
        post.path = f"{parent.path}/{_segment(post.pk)}"
        post.save(update_fields=["path"])
        cls._invalidate_posts(post, parent)
        log(
            user,
            EventType.POST_CREATED,
            {
                "post_id": post.pk,
                "parent_id": parent.pk,
                "root_id": root.pk,
                "media_id": parent.media_id,
            },
        )
        NotificationService.notify_reply(post)
        return post

    @classmethod
    @transaction.atomic
    def update_post(cls, user, post, title=None, body=None):
        try:
            post = Post.objects.select_for_update().get(pk=post.pk)
        except Post.DoesNotExist:
            raise PostNotFound(f"Post {post.pk} not found.")
        if post.author_id != user.pk:
            raise NotPostAuthorError("Only the author can edit this post.")
        if post.is_deleted:
            raise InvalidPostDataError("Deleted posts cannot be edited.")
        if title is None and body is None:
            return post
        new_title = post.title if title is None else (title or "").strip()
        new_body = post.body if body is None else (body or "")
        if post.parent_id is None and not new_title:
            raise InvalidPostDataError("Top-level posts require a title.")
        if post.parent_id is not None and not new_body.strip():
            raise InvalidPostDataError("Replies require a body.")
        if (new_title, new_body) == (post.title, post.body):
            return post
        post.title, post.body = new_title, new_body
        post.save(update_fields=["title", "body", "updated_at"])
        cls._invalidate_posts(post)
        activity = log(user, EventType.POST_UPDATED, {"post_id": post.pk})
        NotificationService.notify_post_changed(
            post, activity.event_type, activity_id=activity.pk
        )
        return post

    @classmethod
    @transaction.atomic
    def delete_post(cls, user, post):
        try:
            post = Post.objects.select_for_update().get(pk=post.pk)
        except Post.DoesNotExist:
            raise PostNotFound(f"Post {post.pk} not found.")
        if post.author_id != user.pk:
            raise NotPostAuthorError("Only the author can delete this post.")
        if not post.is_deleted:
            post.is_deleted = True
            post.title = ""
            post.body = ""
            post.save(update_fields=["is_deleted", "title", "body", "updated_at"])
            cls._invalidate_posts(post)
            activity = log(user, EventType.POST_DELETED, {"post_id": post.pk})
            NotificationService.notify_post_changed(
                post, activity.event_type, activity_id=activity.pk
            )
        return post

    @classmethod
    def get_post(cls, post_id):
        try:
            return Post.objects.select_related("author", "media").get(pk=post_id)
        except Post.DoesNotExist:
            raise PostNotFound(f"Post {post_id} not found.")

    @classmethod
    def detail(cls, post, user=None):
        data = cached_namespace(
            CACHE_PREFIX,
            f"post:{post.pk}",
            POST_DETAIL_TTL,
            lambda: cls._payload(
                Post.objects.with_counts().with_author().get(pk=post.pk)
            ),
        )
        return cls._personalize([data], user)[0]

    @classmethod
    def thread(cls, root_post, user=None):
        root_id = root_post.root_id or root_post.pk
        items = cached_namespace(
            CACHE_PREFIX,
            f"thread:{root_id}",
            POST_THREAD_TTL,
            lambda: [
                cls._payload(node)
                for node in Post.objects.in_thread(root_id)
                .with_counts()
                .with_author()[:THREAD_NODE_LIMIT]
            ],
        )
        return cls._personalize(items, user)

    @classmethod
    def feed(cls, media, sort=SORT_HOT, limit=20, offset=0, user=None):
        if sort not in SORT_CHOICES:
            sort = SORT_HOT
        limit, offset = _pagination(limit, offset)
        qs = Post.objects.top_level_for_media(media).with_author()
        total = qs.count()
        items = cached_namespace(
            CACHE_PREFIX,
            f"feed:{media.pk}",
            POST_FEED_TTL,
            lambda: cls._feed_page(qs, sort, limit, offset),
            params={"sort": sort, "limit": limit, "offset": offset},
        )
        return cls._personalize(items, user), total

    @classmethod
    def list_by_author(cls, author, limit=20, offset=0, user=None):
        limit, offset = _pagination(limit, offset)
        qs = Post.objects.for_author(author).with_counts().with_author().newest()
        total = qs.count()
        items = [cls._payload(row) for row in qs[offset : offset + limit]]
        return cls._personalize(items, user), total

    @classmethod
    def list_movies_by_author(
        cls, author, *, limit=10, offset=0, viewer=None, include_tv=False
    ):
        UserService.enforce_profile_content_access(author, viewer)
        qs = (
            Post.objects.movie_comments_by(author, include_tv=include_tv)
            .with_counts()
            .with_author()
        )
        total = qs.count()
        items = []
        for row in qs[offset : offset + limit]:
            item = cls._payload(row)
            item.update(
                media_title=row.media.title,
                media_poster=row.media.poster_path,
                media_year=row.media.release_date.year
                if row.media.release_date
                else None,
                tmdb_id=row.media.tmdb_id,
            )
            items.append(item)
        return cls._personalize(items, viewer), total
