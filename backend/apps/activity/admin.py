from django.contrib import admin

from apps.activity.models import Activity


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ["timestamp", "user_id", "event_type", "short_props"]
    list_filter = ["event_type", "timestamp"]
    search_fields = ["user_id", "properties__movie_id"]  # JSON field lookup
    readonly_fields = ["timestamp", "user_id", "event_type", "properties", "context"]

    def short_props(self, obj):
        return str(obj.properties)[:50]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
