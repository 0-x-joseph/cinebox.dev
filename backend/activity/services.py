from .models import Activity


def log_with_req(request, event_type, properties=None):
    if properties is None:
        properties = {}

    context = {
        "ip": request.Meta.get("REMOTE_ADDR"),
        "user_agent": request.Meta.get("HTTP_USER_AGENT"),
        "referrer": request.Meta.get("HTTP_REFERER"),
        "path": request.path,
    }

    if not request.session.session_key:
        request.session.save()

    Activity.objects.create(
        user=request.user if request.user.is_authenticated else None,
        session=request.session.session_key,
        event_type=event_type,
        properties=properties,
        context=context,
    )
