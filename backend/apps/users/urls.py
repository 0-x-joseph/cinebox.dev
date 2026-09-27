from django.urls import path

from apps.users.views.profile import me, get_user

urlpatterns = [
    path("me/", me, name="me"),
    path("<str:username>/", get_user, name="get-user"),
]
