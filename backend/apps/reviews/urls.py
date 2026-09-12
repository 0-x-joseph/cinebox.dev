from django.urls import path
from apps.reviews.views import (
    create_review,
    list_reviews,
    list_user_reviews,
    review_detail,
)

urlpatterns = [
    path("", create_review, name="create-review"),
    path("media/<int:tmdb_id>/", list_reviews, name="list-reviews"),
    path("user/<str:username>", list_user_reviews, name="list-user-reviews"),
    path("review/<int:pk>/", review_detail, name="get-review-by-id"),
]
