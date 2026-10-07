from django.contrib import admin

from apps.posts.models import Post


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "author",
        "media",
        "parent",
        "root",
        "depth",
        "is_deleted",
        "created_at",
    )
    list_filter = ("is_deleted", "depth")
    search_fields = ("title", "body", "author__username")
