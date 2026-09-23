from django.urls import path

from apps.chat import views

app_name = "chat"

urlpatterns = [
    path("conversations/", views.list_conversations_view, name="list-conversations"),
    path(
        "conversations/direct/",
        views.create_direct_view,
        name="create-direct",
    ),
    path(
        "conversations/group/",
        views.create_group_view,
        name="create-group",
    ),
    path(
        "conversations/<int:conversation_id>/messages/",
        views.message_history_view,
        name="message-history",
    ),
    path("presence/online/", views.presence_online_view, name="presence-online"),
]
