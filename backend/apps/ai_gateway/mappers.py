from apps.activity.choices import EventType
from apps.media.models import Media

_EVENT_ACTION = {
    EventType.MOVIE_VIEW: ("view", "movie"),
    EventType.TV_VIEW: ("view", "tv"),
    EventType.ADDED_WATCHLIST: ("watchlist", None),
    EventType.REVIEWED: ("rate", None),
}


def activity_to_interaction(activity):
    """
    Return an InteractionEvent payload, or none if not mappable.
    """
    if activity.user is None:
        return None
    if activity.event_type not in _EVENT_ACTION:
        return None
    action, forced_type = _EVENT_ACTION[activity.event_type]
    props = activity.properties or {}

    if activity.event_type == EventType.REVIEWED:
        media = Media.objects.filter(pk=props.get("media")).first()
        if media is None or props.get("rating") is None:
            return None
        return {
            "user_id": str(activity.user_id),
            "tmdb_id": media.tmdb_id,
            "content_type": media.media_type,
            "action": action,
            "rating_value": float(props["rating"]) * 2.0,
        }
    tmdb_id = props.get("tmdb_id")
    content_type = forced_type or props.get("media_type")
    if tmdb_id is None or content_type is None:
        return None
    return {
        "user_id": str(activity.user_id),
        "tmdb_id": tmdb_id,
        "content_type": content_type,
        "action": action,
        "rating_value": None,
    }
