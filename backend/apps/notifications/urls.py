from django.urls import path

from apps.notifications.views import (
    get_notifications,
    legacy_get_notifications,
    mark_all_read,
    mark_read,
    toggle_read,
    unread_count,
)

urlpatterns = [
    path("", get_notifications, name="notifications-list"),
    path("unread-count/", unread_count, name="notifications-unread-count"),
    path("read-all/", mark_all_read, name="notifications-read-all"),
    path("<int:pk>/read/", mark_read, name="notifications-read"),
    path("toggle-read/", toggle_read, name="toggle-read"),
    path("<str:username>/", legacy_get_notifications, name="get-notifications"),
]
