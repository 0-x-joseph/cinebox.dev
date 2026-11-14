"""Offline demo fixtures with explicit ownership and atomic batch lifecycles.

Bulk writes intentionally bypass application signals: fixture activity must not
enter the AI outbox, send mail, or broadcast WebSocket events. Derived state
(thread paths, follow counters, notifications) is constructed here instead.
"""

import random
from collections import Counter
from datetime import date, timedelta

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.core.management.base import CommandError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.chat.models import Conversation, ConversationParticipant, Message
from apps.demo_data.catalogue import DISCUSSIONS, PERSONAS, REPLIES, TITLES
from apps.demo_data.models import SeedBatch, SeedRecord
from apps.media.models import Media
from apps.notifications.models import Notification
from apps.posts.models import Post
from apps.preferences.models import MediaPreference
from apps.reactions.models import PostVote, Reaction
from apps.social.models import Follow
from apps.watchlists.models import Watchlist, WatchlistItem

User = get_user_model()


def batch_counts(batch):
    return {
        f"{row['content_type__app_label']}.{row['content_type__model']}": row["count"]
        for row in batch.records.values(
            "content_type__app_label", "content_type__model"
        ).annotate(count=Count("id"))
    }


def invalidate_data(posts, media_ids):
    from apps.posts.services import PostService
    from apps.preferences.services import MediaPreferenceService
    from apps.reactions.services import PostVoteService
    from apps.watchlists.services import WatchlistService

    try:
        cache.get("demo_data:cache_probe")
    except Exception:
        # Offline seeding/cleanup should not retry a dead Redis connection for
        # every fixture row. Application caches have bounded TTLs as a fallback.
        return
    for post in posts:
        # Pass the snapshot so feed/thread namespaces are invalidated even
        # after deletion.
        PostService.invalidate_post(post)
        PostVoteService._invalidate_post(post.pk)
    for media_id in media_ids:
        MediaPreferenceService._invalidate_media(media_id)
    WatchlistService.invalidate()


class DemoSeeder:
    def __init__(self, batch, users, seed, password):
        self.batch = batch
        self.user_count = users
        self.random = random.Random(f"{batch.label}:{seed}")
        self.now = timezone.now()
        self.password = password
        self.notifications = {}
        self.activities = []

    def age(self, days=28):
        return self.now - timedelta(minutes=self.random.randint(5, days * 24 * 60))

    def register(self, objects):
        if objects:
            content_type = ContentType.objects.get_for_model(objects[0])
            SeedRecord.objects.bulk_create(
                [
                    SeedRecord(
                        batch=self.batch,
                        content_type=content_type,
                        object_id=str(obj.pk),
                    )
                    for obj in objects
                ],
                batch_size=500,
            )

    def insert(self, objects, time_fields=(), dates=None):
        if not objects:
            return []
        model = type(objects[0])
        model.objects.bulk_create(objects, batch_size=500)
        if time_fields:
            # auto_now/auto_now_add run during bulk_create; backdate afterwards.
            for obj, timestamp in zip(objects, dates or [self.age() for _ in objects]):
                for field in time_fields:
                    setattr(obj, field, timestamp)
            model.objects.bulk_update(objects, time_fields, batch_size=500)
        self.register(objects)
        return objects

    def activity(self, user, event, timestamp, **properties):
        self.activities.append(
            Activity(
                user=user,
                event_type=event,
                timestamp=timestamp,
                properties=properties,
                context={"seed_batch": self.batch.label, "synthetic": True},
            )
        )

    def notification(self, recipient, actor, target, event, timestamp):
        if recipient.pk == actor.pk:
            return
        content_type = ContentType.objects.get_for_model(target)
        key = (recipient.pk, actor.pk, content_type.pk, str(target.pk), event)
        self.notifications.setdefault(
            key,
            (
                Notification(
                    recipient=recipient,
                    actor=actor,
                    content_type=content_type,
                    object_id=str(target.pk),
                    event_type=event,
                    read=self.random.random() < 0.4,
                ),
                timestamp,
            ),
        )

    def create_users(self):
        users = []
        for index in range(self.user_count):
            handle, name, bio = PERSONAS[index % len(PERSONAS)]
            suffix = f"{index // len(PERSONAS) + 1}" if index >= len(PERSONAS) else ""
            username = f"demo_{self.batch.label}_{handle}{suffix}"
            user = User(
                username=username,
                email=f"{username}@demo.invalid",
                display_name=f"{name} (demo)",
                bio=f"[Demo: {self.batch.label}] {bio}",
                avatar=f"https://api.dicebear.com/9.x/notionists/svg?seed={username}",
                is_active=True,
                is_staff=False,
                is_superuser=False,
                date_of_birth=date(1985 + index % 15, 1 + index % 12, 10),
            )
            user.set_unusable_password()
            users.append(user)
        if User.objects.filter(username__in=[user.username for user in users]).exists():
            raise CommandError(
                "A demo username is already owned outside this batch; "
                "choose another label."
            )
        if self.password:
            encoded = make_password(self.password)
            for user in users:
                user.password = encoded
        joined = [
            self.now - timedelta(days=self.random.randint(30, 120)) for _ in users
        ]
        self.insert(users, ("date_joined", "created_at", "updated_at"), joined)
        for user in users:
            user.last_active = self.age(3)
        User.objects.bulk_update(users, ["last_active"])
        self.insert(
            [
                EmailAddress(user=user, email=user.email, verified=True, primary=True)
                for user in users
            ]
        )
        return users

    def create_media(self):
        media = []
        for tmdb_id, kind, title, released, genres, score, poster, overview in TITLES:
            obj, created = Media.objects.get_or_create(
                tmdb_id=tmdb_id,
                media_type=kind,
                defaults={
                    "id": f"{tmdb_id}_{kind}",
                    "title": title,
                    "overview": overview,
                    "release_date": date.fromisoformat(released),
                    "vote_average": score,
                    "genres": [{"id": pk, "name": name} for pk, name in genres],
                    "poster_path": f"https://image.tmdb.org/t/p/w500/{poster}",
                },
            )
            if created:
                self.register([obj])
            media.append(obj)
        return media

    def create_watchlists(self, users, media):
        watchlists = []
        for user in users:
            for name, description, visibility, default in (
                (
                    "My Watchlist",
                    "Keeping track of what to watch next.",
                    "private",
                    True,
                ),
                ("Worth a rewatch", "Stories I keep coming back to.", "public", False),
                (
                    "Weekend picks",
                    "A few ideas for the next movie night.",
                    "public",
                    False,
                ),
            ):
                watchlists.append(
                    Watchlist(
                        user=user,
                        name=name,
                        description=f"[Demo: {self.batch.label}] {description}",
                        visibility=visibility,
                        is_default=default,
                    )
                )
        self.insert(watchlists, ("created_at", "updated_at"))
        items = []
        for watchlist in watchlists:
            selected = self.random.sample(media, self.random.randint(5, 10))
            for item in selected:
                items.append(
                    WatchlistItem(
                        watchlist=watchlist,
                        media=item,
                        status=self.random.choice(WatchlistItem.Status.values),
                    )
                )
        dates = [
            item.watchlist.created_at
            + timedelta(
                seconds=self.random.randint(
                    0, int((self.now - item.watchlist.created_at).total_seconds())
                )
            )
            for item in items
        ]
        self.insert(items, ("added_at", "updated_at"), dates)
        for watchlist in watchlists:
            watchlist.updated_at = max(
                item.updated_at for item in items if item.watchlist_id == watchlist.pk
            )
        Watchlist.objects.bulk_update(watchlists, ["updated_at"])
        for item in items:
            self.activity(
                item.watchlist.user,
                EventType.WATCHLIST_ITEM_ADDED,
                item.added_at,
                watchlist_id=item.watchlist_id,
                media_id=item.media_id,
            )

    def create_follows(self, users):
        follows = []
        for user in users:
            others = [other for other in users if other.pk != user.pk]
            for other in self.random.sample(
                others, min(len(others), self.random.randint(3, 7))
            ):
                follows.append(Follow(follower=user, following=other))
        self.insert(follows, ("created_at",))
        incoming = Counter(follow.following_id for follow in follows)
        outgoing = Counter(follow.follower_id for follow in follows)
        for user in users:
            user.followers_count = incoming[user.pk]
            user.following_count = outgoing[user.pk]
        User.objects.bulk_update(users, ["followers_count", "following_count"])
        for follow in follows:
            self.notification(
                follow.following,
                follow.follower,
                follow.follower,
                Notification.Type.FOLLOW,
                follow.created_at,
            )
            self.activity(
                follow.follower,
                EventType.FOLLOWED_USER,
                follow.created_at,
                followed_user_id=str(follow.following_id),
            )

    def create_preferences(self, users, media):
        preferences, reactions = [], []
        for user in users:
            for item in self.random.sample(media, 10):
                rate = self.random.choice([2.5, 3.0, 3.5, 4.0, 4.5, 5.0])
                preferences.append(MediaPreference(user=user, media=item, rate=rate))
                reactions.append(
                    Reaction(
                        user=user,
                        media=item,
                        kind=Reaction.Kind.LIKE
                        if rate >= 3.5
                        else Reaction.Kind.DISLIKE,
                    )
                )
        self.insert(preferences, ("created_at", "updated_at"))
        self.insert(reactions, ("created_at",))
        for preference in preferences:
            self.activity(
                preference.user,
                EventType.MEDIA_RATED,
                preference.created_at,
                media_id=preference.media_id,
                rating=preference.rate,
            )

    def create_posts(self, users, media):
        posts = []
        for index in range(len(users) * 2):
            title, body = DISCUSSIONS[index % len(DISCUSSIONS)]
            item = media[index % len(media)]
            posts.append(
                Post(
                    author=users[index % len(users)],
                    media=item,
                    title=f"{item.title}: {title}",
                    body=body,
                    path="",
                    depth=0,
                )
            )
        self.insert(posts, ("created_at", "updated_at"))
        for post in posts:
            post.path = f"{post.pk:08d}"
            post.root = post
        Post.objects.bulk_update(posts, ["path", "root"])
        replies = []
        for post in posts:
            others = [user for user in users if user.pk != post.author_id]
            for author in self.random.sample(others, min(3, len(others))):
                replies.append(
                    Post(
                        author=author,
                        media=post.media,
                        parent=post,
                        root=post,
                        body=f"@{post.author.username} {self.random.choice(REPLIES)}",
                        path="",
                        depth=1,
                    )
                )
        dates = [
            min(
                self.now - timedelta(minutes=1),
                reply.parent.created_at + timedelta(hours=1),
            )
            for reply in replies
        ]
        self.insert(replies, ("created_at", "updated_at"), dates)
        for reply in replies:
            reply.path = f"{reply.parent.path}/{reply.pk:08d}"
            self.notification(
                reply.parent.author,
                reply.author,
                reply,
                Notification.Type.REPLY,
                reply.created_at,
            )
        Post.objects.bulk_update(replies, ["path"])
        all_posts = posts + replies
        votes = []
        for post in all_posts:
            others = [user for user in users if user.pk != post.author_id]
            for user in self.random.sample(
                others, min(len(others), self.random.randint(2, 8))
            ):
                votes.append(
                    PostVote(
                        user=user,
                        post=post,
                        value=1 if self.random.random() < 0.85 else -1,
                    )
                )
        self.insert(
            votes,
            ("created_at", "updated_at"),
            [vote.post.created_at for vote in votes],
        )
        for vote in votes:
            self.notification(
                vote.post.author,
                vote.user,
                vote.post,
                Notification.Type.UPVOTE
                if vote.value == PostVote.UPVOTE
                else Notification.Type.DOWNVOTE,
                vote.created_at,
            )
        for post in all_posts:
            self.activity(
                post.author,
                EventType.POST_CREATED,
                post.created_at,
                post_id=post.pk,
                media_id=post.media_id,
            )
        return all_posts

    def create_chats(self, users):
        conversations = []
        members = []
        for index in range(0, len(users), 4):
            group = users[index : index + 4]
            if len(group) < 2:
                continue
            conversations.append(
                Conversation(
                    kind="group", name="Weekend movie club (demo)", created_by=group[0]
                )
            )
            members.append(group)
        for index in range(0, len(users) - 1, 2):
            conversations.append(Conversation(kind="direct", created_by=users[index]))
            members.append(users[index : index + 2])
        self.insert(conversations, ("created_at", "updated_at"))
        participants, messages, dates = [], [], []
        for conversation, group in zip(conversations, members):
            participants.extend(
                ConversationParticipant(conversation=conversation, user=user)
                for user in group
            )
            for index in range(6):
                messages.append(
                    Message(
                        conversation=conversation,
                        sender=group[index % len(group)],
                        body=REPLIES[index % len(REPLIES)],
                    )
                )
                dates.append(
                    min(
                        self.now,
                        conversation.created_at + timedelta(minutes=index * 10),
                    )
                )
            conversation.updated_at = dates[-1]
        self.insert(
            participants,
            ("joined_at",),
            [member.conversation.created_at for member in participants],
        )
        self.insert(messages, ("created_at",), dates)
        Conversation.objects.bulk_update(conversations, ["updated_at"])

    def run(self):
        users = self.create_users()
        media = self.create_media()
        self.create_watchlists(users, media)
        self.create_follows(users)
        self.create_preferences(users, media)
        posts = self.create_posts(users, media)
        self.create_chats(users)
        self.insert(
            [item[0] for item in self.notifications.values()],
            ("timestamp",),
            [item[1] for item in self.notifications.values()],
        )
        self.insert(self.activities)
        transaction.on_commit(
            lambda: invalidate_data(posts, [item.pk for item in media])
        )


@transaction.atomic
def seed_demo(label, users=24, seed=42, password=None):
    batch, created = SeedBatch.objects.get_or_create(label=label)
    batch = SeedBatch.objects.select_for_update().get(pk=batch.pk)
    if not created:
        if batch.completed_at or batch.cleaned_at:
            return batch, False
        raise CommandError(
            f"Batch {label!r} is incomplete; clean it up before reseeding."
        )
    batch.configuration = {"users": users, "random_seed": seed, "version": 1}
    DemoSeeder(batch, users, seed, password).run()
    batch.completed_at = timezone.now()
    batch.save(update_fields=["configuration", "completed_at"])
    return batch, True


@transaction.atomic
def cleanup_demo(label, prune_media=False, dry_run=False):
    try:
        batch = SeedBatch.objects.select_for_update().get(label=label)
    except SeedBatch.DoesNotExist:
        raise CommandError(f"No seed batch named {label!r}.")
    records = list(batch.records.select_related("content_type"))
    by_model = {}
    for record in records:
        model = record.content_type.model_class()
        if model:
            by_model.setdefault(model, []).append(record.object_id)
    counts = batch_counts(batch)
    if dry_run:
        return counts, []
    user_ids = by_model.get(User, [])
    posts = list(Post.objects.filter(pk__in=by_model.get(Post, [])))
    media_ids = set(
        MediaPreference.objects.filter(user_id__in=user_ids).values_list(
            "media_id", flat=True
        )
    )
    # Follow's delete receiver expects both users to exist. Delete these edges
    # first, including any real user's subsequently-created follow to a demo user.
    Follow.objects.filter(
        Q(follower_id__in=user_ids) | Q(following_id__in=user_ids)
    ).delete()
    # Generic notification targets and SET_NULL message senders do not cascade.
    Notification.objects.filter(
        content_type=ContentType.objects.get_for_model(Post),
        object_id__in=[str(post.pk) for post in posts],
    ).delete()
    Message.objects.filter(sender_id__in=user_ids).delete()
    for model in (
        Notification,
        PostVote,
        Reaction,
        MediaPreference,
        WatchlistItem,
        Watchlist,
        ConversationParticipant,
        Message,
        Conversation,
        Post,
        Activity,
        EmailAddress,
        User,
    ):
        model.objects.filter(pk__in=by_model.get(model, [])).delete()
    media_type = ContentType.objects.get_for_model(Media)
    batch.records.exclude(content_type=media_type).delete()
    retained = []
    for media in Media.objects.filter(pk__in=by_model.get(Media, [])):
        referenced = any(
            relation.related_model.objects.filter(
                **{relation.field.name: media}
            ).exists()
            for relation in Media._meta.related_objects
            if relation.one_to_many or relation.one_to_one
        )
        if prune_media and not referenced:
            media_id = str(media.pk)
            media.delete()
            batch.records.filter(content_type=media_type, object_id=media_id).delete()
        else:
            retained.append(media.pk)
    batch.cleaned_at = timezone.now()
    batch.save(update_fields=["cleaned_at"])
    # Retain the tombstone so a restart with automatic seeding doesn't recreate
    # data intentionally removed by an operator.
    transaction.on_commit(lambda: invalidate_data(posts, media_ids))
    return counts, retained
