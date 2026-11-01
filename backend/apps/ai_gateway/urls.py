from django.urls import path, re_path

from apps.ai_gateway import views

urlpatterns = [
    re_path(r"^chat/?$", views.ai_chat_relay, name="ai-chat"),
    path("interactions/", views.ai_interaction, name="ai-interaction"),
    path("recommend/for-you/", views.ai_for_you, name="ai-for-you"),
    path(
        "recommend/by-description/", views.ai_by_description, name="ai-by-description"
    ),
    path("recommend/by-cast/", views.ai_by_cast, name="ai-by-cast"),
    path("recommend/by-covers/", views.ai_by_covers, name="ai-by-covers"),
    path("data/import/", views.ai_data_import, name="ai-data-import"),
    path("data/export/", views.ai_data_export, name="ai-data-export"),
    path("analytics/catalog/", views.ai_catalog, name="ai-analytics-catalog"),
    path(
        "analytics/catalog/export/",
        views.ai_catalog_export,
        name="ai-analytics-catalog-export",
    ),
    path("analytics/operations/", views.ai_operations, name="ai-analytics-operations"),
    path("analytics/overview/", views.ai_overview, name="ai-analytics-overview"),
    path("analytics/users/me/", views.ai_user_analytics, name="ai-analytics-me"),
    re_path(r"^(?P<path>.*)$", views.ai_proxy_view, name="ai-proxy"),
]
