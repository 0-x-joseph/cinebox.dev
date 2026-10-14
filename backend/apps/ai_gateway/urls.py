from django.urls import path, re_path

from apps.ai_gateway.views import ai_chat_relay, ai_proxy_view

urlpatterns = [
    path("chat/", ai_chat_relay, name="ai-chat"),
    re_path(r"^(?P<path>.*)$", ai_proxy_view, name="ai-proxy"),
]
