from django.contrib import admin

from apps.notifications.models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ["id", "recipient", "actor", "event_type", "read", "timestamp"]
    list_filter = ["event_type", "read", "timestamp"]
    search_fields = ["recipient__username", "actor__username"]
    list_select_related = ["recipient", "actor"]
    readonly_fields = ["timestamp"]
    raw_id_fields = ["recipient", "actor"]
