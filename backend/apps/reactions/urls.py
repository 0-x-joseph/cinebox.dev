from django.urls import path
from apps.reactions.views import (
    bulk_media_reactions,
    react_to_media,
    get_media_reactions,
)

app_name = "reactions"

urlpatterns = [
    # Bulk (must come before the <int:media_id> pattern, otherwise "bulk" won't match)
    path("bulk/", bulk_media_reactions, name="bulk"),
    # Per-media endpoints
    path("media/<str:media_id>/", react_to_media, name="react"),
    path("media/<str:media_id>/state/", get_media_reactions, name="state"),
]
