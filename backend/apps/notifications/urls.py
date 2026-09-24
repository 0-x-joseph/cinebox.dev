from django.urls import path
from apps.notifications.views import get_notifications, toggle_read

urlpatterns = [
    path("toggle-read/", toggle_read, name="toggle-read"),
    path("<str:username>/", get_notifications, name="get-notifications"),
]
