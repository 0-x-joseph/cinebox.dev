from django.contrib import admin

from apps.social.models import Follow


@admin.register(Follow)
class FollowAdmin(admin.ModelAdmin):
    list_display = ["follower", "following", "created_at"]
    list_filter = ["created_at"]
    search_fields = ["following__username", "follower__username"]
    readonly_fields = ["created_at"]
    ordering = ["-created_at"]
