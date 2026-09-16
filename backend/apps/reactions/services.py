from apps.reactions.models import Reaction
from apps.activity.services import log
from apps.activity.choices import EventType
from django.db.models import Count

KIND_TO_EVENT = {
    Reaction.Kind.LIKE: EventType.LIKE,
    Reaction.Kind.DISLIKE: EventType.DISLIKE,
}


def react(user, media, kind):
    """
    Toggle-style reaction for a user on a media.

    Returns (reaction, created, changed):
      - No existing reaction       → creates one        → (obj, True, False)
      - Same kind exists           → removes it (toggle) → (None, False, True)
      - Different kind exists      → switches kind       → (obj, False, True)
    """
    existing = Reaction.objects.filter(user=user, media=media).first()

    if existing is None:
        reaction = Reaction.objects.create(user=user, media=media, kind=kind)
        log(
            user,
            KIND_TO_EVENT[kind],
            {"media_id": media.pk, "created": True, "changed": False},
        )
        return reaction, True, False

    if existing.kind == kind:
        existing.delete()
        log(
            user,
            EventType.REACTION_REMOVED,
            {"media_id": media.pk, "removed": True},
        )
        return None, False, True

    existing.kind = kind
    existing.save(update_fields=["kind"])
    log(
        user,
        KIND_TO_EVENT[kind],
        {"media_id": media.pk, "created": False, "changed": True},
    )
    return existing, False, True


def get_reaction_counts(media):
    """Returns {'like': 42, 'dislike': 3} for a given media."""
    rows = (
        Reaction.objects.filter(media=media).values("kind").annotate(count=Count("id"))
    )
    return {row["kind"]: row["count"] for row in rows}


def get_user_reaction(user, media):
    """Returns 'like', 'dislike', or None."""
    reaction = Reaction.objects.filter(user=user, media=media).first()
    return reaction.kind if reaction else None


def get_bulk_user_reactions(user, media_ids):
    """Returns {media_id: kind} — use on list views to avoid N+1."""
    rows = Reaction.objects.filter(user=user, media_id__in=media_ids).values_list(
        "media_id", "kind"
    )
    return dict(rows)


def get_bulk_reaction_counts(media_ids):
    """Returns {media_id: {'like': N, 'dislike': M}} — use on list views."""
    rows = (
        Reaction.objects.filter(media_id__in=media_ids)
        .values("media_id", "kind")
        .annotate(count=Count("id"))
    )
    result = {}
    for row in rows:
        result.setdefault(row["media_id"], {})[row["kind"]] = row["count"]
    return result
