from django.db import models


class PostQuerySet(models.QuerySet):
    def with_counts(self):
        return self.annotate(
            upvotes=models.Count(
                "votes", filter=models.Q(votes__value=1), distinct=True
            ),
            downvotes=models.Count(
                "votes", filter=models.Q(votes__value=-1), distinct=True
            ),
            replies_count=models.Count("children", distinct=True),
        )

    def with_author(self):
        return self.select_related("author")

    def with_media(self):
        return self.select_related("media")

    def top_level_for_media(self, media):
        return self.filter(media=media, parent__isnull=True)

    def in_thread(self, root_id):
        return self.filter(models.Q(pk=root_id) | models.Q(root_id=root_id)).order_by(
            "path"
        )

    def participant_author_ids(self, post):
        return (
            self.filter(
                models.Q(pk=post.parent_id)
                | models.Q(
                    root_id=post.root_id or post.pk,
                    path__startswith=f"{post.path}/",
                )
            )
            .order_by()
            .values_list("author_id", flat=True)
            .distinct()
        )

    def for_author(self, author):
        return self.filter(author=author)

    def movie_comments_by(self, author, *, include_tv=False):
        media_types = ("movie", "tv") if include_tv else ("movie",)
        return (
            self.for_author(author)
            .filter(media__media_type__in=media_types, is_deleted=False)
            .select_related("media")
            .order_by("-created_at", "-pk")
        )

    def newest(self):
        return self.order_by("-created_at")

    def top_ranked(self):
        return (
            self.with_counts()
            .annotate(score=models.F("upvotes") - models.F("downvotes"))
            .order_by("-score", "-created_at")
        )
