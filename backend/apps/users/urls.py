from django.urls import path
from .views.auth import (
    forgot_password,
    register,
    logout,
    reset_password,
    forgot_password,
)
from .views.profile import me, get_user
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenVerifyView,
    TokenRefreshView,
)

urlpatterns = [
    path("auth/register/", register, name="register"),
    path("auth/token/", TokenObtainPairView.as_view()),
    path("auth/token/refresh/", TokenRefreshView.as_view()),
    path("auth/token/verify/", TokenVerifyView.as_view()),
    path("auth/logout/", logout, name="logout"),
    path("auth/forgot-password/", forgot_password, name="forgot-password"),
    path("auth/reset-password/", reset_password, name="reset-password"),
    path("users/me/", me, name="me"),
    path("users/<str:username>/", get_user, name="get-user"),
]
