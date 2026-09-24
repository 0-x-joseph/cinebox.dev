from django.contrib import admin

from apps.reactions.models import PostVote, Reaction


@admin.register(Reaction)
class ReactionAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "media", "kind", "created_at"]
    list_filter = [
        "kind",
    ]
    search_fields = [
        "user__username",
    ]


@admin.register(PostVote)
class PostVoteAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "post", "value", "created_at", "updated_at"]
    list_filter = [
        "value",
    ]
    search_fields = [
        "user__username",
    ]
