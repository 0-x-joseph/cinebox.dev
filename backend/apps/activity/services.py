from .models import Activity


def log_with_req(request, event_type, properties=None):
    if properties is None:
        properties = {}

    context = {
        "ip": request.META.get("REMOTE_ADDR"),
        "user_agent": request.META.get("HTTP_USER_AGENT"),
        "referrer": request.META.get("HTTP_REFERER"),
        "path": request.path,
    }

    session_key = request.session.session_key
    if not session_key:
        session_key = ""

    user = request.user if request.user.is_authenticated else None
    return Activity.objects.create(
        user=user,
        session=session_key,
        event_type=event_type,
        properties=properties,
        context=context,
    )


def log(user, event_type, properties=None):
    if properties is None:
        properties = {}

    context = {}

    return Activity.objects.create(
        user=user,
        event_type=event_type,
        properties=properties,
        context=context,
    )
