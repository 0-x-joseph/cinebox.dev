from .models import Activity
from django.contrib.auth.models import AnonymousUser


def log_with_req(request, event_type, properties=None):
    if properties is None:
        properties = {}

    context = {
        "ip": request.META.get("REMOTE_ADDR"),
        "user_agent": request.META.get("HTTP_USER_AGENT"),
        "referrer": request.META.get("HTTP_REFERER"),
        "path": request.path,
    }

    user = request.user
    if not user:
        user = AnonymousUser()
    session_key = request.session.session_key
    if not session_key:
        session_key = ""

    return Activity.objects.create(
        user=request.user,
        session=session_key,
        event_type=event_type,
        properties=properties,
        context=context,
    )
