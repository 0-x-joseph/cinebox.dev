from apps.reviews.models import Review
from apps.reviews.serializers import ReviewSerializer
from core.cache import CACHE_VERSION, cache_delete, cached

REVIEW_LIST_TTL = 300


def _media_reviews_key(tmdb_id):
    return f"reviews:media:{CACHE_VERSION}:{tmdb_id}"


def _user_reviews_key(username):
    return f"reviews:user:{CACHE_VERSION}:{username}"


def get_media_reviews(tmdb_id):
    def load():
        qs = (
            Review.objects.filter(media__tmdb_id=tmdb_id)
            .select_related("user")
            .order_by("-created_at")
        )
        return {"count": qs.count(), "results": ReviewSerializer(qs, many=True).data}

    return cached(_media_reviews_key(tmdb_id), REVIEW_LIST_TTL, load)


def get_user_reviews(username):
    def load():
        qs = (
            Review.objects.filter(user__username=username)
            .select_related("user")
            .order_by("-created_at")
        )
        return {"count": qs.count(), "results": ReviewSerializer(qs, many=True).data}

    return cached(_user_reviews_key(username), REVIEW_LIST_TTL, load)


def invalidate_review_caches(review):
    cache_delete(_media_reviews_key(review.media.tmdb_id))
    cache_delete(_user_reviews_key(review.user.username))
