from django.db import models
from django.contrib.auth import get_user_model
from apps.media.models import Media

User = get_user_model()


class Reaction(models.Model):
    class Kind(models.TextChoices):
        LIKE = "like", "Like"
        DISLIKE = "dislike", "Dislike"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reactions")
    kind = models.CharField(max_length=10, choices=Kind.choices, db_index=True)

    media = models.ForeignKey(Media, on_delete=models.CASCADE)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [["user", "media"]]
        indexes = [
            models.Index(fields=["media", "kind"]),
        ]

    def __str__(self):
        return f"{self.user.username} {self.kind} {self.media.title}"


class PostVote(models.Model):
    UPVOTE = 1
    DOWNVOTE = -1

    class VoteKind(models.TextChoices):
        UPVOTE = "upvote", "Upvote"
        DOWNVOTE = "downvote", "Downvote"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="post_votes")
    post = models.ForeignKey(
        "posts.Post", on_delete=models.CASCADE, related_name="votes"
    )
    value = models.SmallIntegerField(choices=VoteKind.choices, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "post"], name="unique_user_post"),
            models.CheckConstraint(
                condition=models.Q(value__in=[1, -1]), name="post_vote_value_pm1"
            ),
        ]
        indexes = [
            models.Index(fields=["post", "value"]),
            models.Index(fields=["user", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.user_id} voted {self.value} on post {self.post_id}"
