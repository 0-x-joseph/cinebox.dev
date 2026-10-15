"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

api_version = getattr(settings, "API_VERSION", "v1")
urlpatterns = [
    path(
        "admin/dj-control-room-base/", include("dj_control_room_base.urls")
    ),  # for base
    path("admin/dj-redis-panel/", include("dj_redis_panel.urls")),  # for redis panel
    path(
        "admin/dj-cache-panel/", include("dj_cache_panel.urls")
    ),  # for the control room
    path(
        "admin/dj-signals-panel/", include("dj_signals_panel.urls")
    ),  # for the control room
    path("admin/dj-urls-panel/", include("dj_urls_panel.urls")),  # for the control room
    path("admin/dj-celery-panel/", include("dj_celery_panel.urls")),  # for celery panel
    path(
        "admin/dj-control-room/", include("dj_control_room.urls")
    ),  # for the control room
    path("admin/", admin.site.urls),
    path("", include("django_prometheus.urls")),
    path(f"api/{api_version}/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        f"api/{api_version}/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path(
        f"api/{api_version}/redoc/",
        SpectacularRedocView.as_view(url_name="schema"),
        name="redoc",
    ),
    path(f"api/{api_version}/users/", include("apps.users.urls")),
    path(f"api/{api_version}/auth/", include("apps.authentication.urls")),
    path(f"api/{api_version}/media/", include("apps.media.urls")),
    path(f"api/{api_version}/social/", include("apps.social.urls")),
    path(f"api/{api_version}/ai/", include("apps.ai_gateway.urls")),
    path(f"api/{api_version}/notifications/", include("apps.notifications.urls")),
    path(f"api/{api_version}/health/", include("apps.health.urls")),
    path(f"api/{api_version}/watchlist/", include("apps.watchlists.urls")),
    path(f"api/{api_version}/reactions/", include("apps.reactions.urls")),
    path(f"api/{api_version}/preferences/", include("apps.preferences.urls")),
    path(f"api/{api_version}/posts/", include("apps.posts.urls")),
    path(f"api/{api_version}/chat/", include("apps.chat.urls")),
    path(f"api/{api_version}/gdpr/", include("apps.gdpr.urls")),
]
