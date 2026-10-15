from apps.activity.choices import EventType
from apps.media.models import Media

_EVENT_ACTION = {
    EventType.MOVIE_VIEW: ("view", "movie"),
    EventType.TV_VIEW: ("view", "tv"),
    EventType.WATCHLIST_ITEM_ADDED: ("watchlist", None),
    EventType.WATCHLIST_ITEM_REMOVED: ("removed_watchlist", None),
    EventType.WATCHLIST_CREATED: ("watchlist", None),
    EventType.WATCHLIST_DELETED: ("removed_watchlist", None),
    EventType.LIKE: ("like", None),
    EventType.DISLIKE: ("dislike", None),
    EventType.MEDIA_RATED: ("rate", None),
}


def activity_to_interaction(activity):
    """
    Return an InteractionEvent payload, or None if not mappable.
    """
    if activity.user is None:
        return None
    if activity.event_type not in _EVENT_ACTION:
        return None
    action, forced_type = _EVENT_ACTION[activity.event_type]
    props = activity.properties or {}

    tmdb_id = props.get("tmdb_id")
    content_type = forced_type or props.get("media_type")

    media_key = props.get("media_id") or props.get("media")
    if (tmdb_id is None or content_type is None) and media_key is not None:
        media = Media.objects.filter(pk=media_key).first()
        if media:
            tmdb_id = media.tmdb_id
            content_type = forced_type or media.media_type

    if tmdb_id is None or content_type is None:
        return None

    rating_value = None
    if activity.event_type == EventType.MEDIA_RATED:
        if props.get("rating") is None:
            return None
        rating_value = float(props["rating"]) * 2.0

    return {
        "user_id": str(activity.user_id),
        "tmdb_id": int(tmdb_id),
        "content_type": content_type,
        "action": action,
        "rating_value": rating_value,
    }
