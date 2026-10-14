from django.urls import path

from apps.users.views.profile import avatar, get_user, me

urlpatterns = [
    path("me/", me, name="me"),
    path("me/avatar/", avatar, name="me-avatar"),
    path("<str:username>/", get_user, name="get-user"),
]
