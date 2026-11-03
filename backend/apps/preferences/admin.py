from django.contrib import admin

from apps.preferences.models import MediaPreference


@admin.register(MediaPreference)
class MediaPreferenceAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "media", "rate", "created_at", "updated_at"]
    list_filter = ["media__media_type", "created_at"]
    search_fields = ["user__username", "media__title", "media__id"]
    raw_id_fields = ["user", "media"]
    readonly_fields = ["created_at", "updated_at"]
    list_select_related = ["user", "media"]
