from allauth.account.utils import user_pk_to_url_str
from allauth.core.internal.httpkit import get_frontend_url
from dj_rest_auth.forms import default_url_generator


def frontend_password_reset_url(request, user, temp_key):
    """The URL-generator hook used by dj-rest-auth's password-reset form."""
    url = get_frontend_url(
        request,
        "password_reset_confirm",
        uid=user_pk_to_url_str(user),
        token=temp_key,
    )
    return url or default_url_generator(request, user, temp_key)
