from django.core import signing

ACTIVATION_SALT = "dj-rest-auth-mfa-activation"


def create_activation_token(user, secret: str) -> str:
    return signing.dumps({"uid": str(user.pk), "secret": secret}, salt=ACTIVATION_SALT)
