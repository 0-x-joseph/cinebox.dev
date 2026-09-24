from django.contrib.auth import get_user_model
from django.db import models

from apps.media.models import Media

User = get_user_model()


class Post(models.Model):
    """
    Placement in a thread comes only from tree metadata
    (parent / root / path / depth — materialized path). There is no
    stored rank/score column, ranking is always derived from PostVote
    rows (score = upvotes - downvotes) plus created_at.
    """

    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name="posts")
    media = models.ForeignKey(Media, on_delete=models.CASCADE, related_name="posts")

    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
    )

    root = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="thread_nodes",
    )

    path = models.CharField(max_length=512, db_index=True)
    depth = models.PositiveSmallIntegerField(default=0, db_index=True)

    title = models.CharField(max_length=300, blank=True, default="")
    body = models.TextField(blank=True, default="")

    is_deleted = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["root", "path"]),
            models.Index(fields=["root", "depth"]),
            models.Index(fields=["parent", "created_at"]),
            models.Index(fields=["author", "-created_at"]),
            models.Index(fields=["media", "-created_at"]),
            models.Index(fields=["media", "parent", "-created_at"]),
        ]

    def __str__(self):
        if self.is_deleted:
            return f"Post {self.pk} [deleted]"
        return f"Post {self.pk}: {self.title[:50]}"

    @property
    def is_top_level(self):
        return self.parent_id is None
