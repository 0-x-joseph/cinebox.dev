"""Shared helpers for the authentication tests."""

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from rest_framework import status

User = get_user_model()

PASSWORD = "Str0ngPass!23"
BASE = "/api/v1/auth/"


class AuthTestMixin:
    def make_user(self, username="user", email=None, password=PASSWORD, verified=True):
        """Create a user and, by default, a confirmed primary address.

        ``ACCOUNT_EMAIL_VERIFICATION`` is honoured during tests (it is read from
        ``.env``), so an account without a verified address cannot log in when the
        policy is mandatory. Pass ``verified=False`` for the un-verified path.
        """
        user = User.objects.create_user(
            username=username, email=email or f"{username}@test.dev", password=password
        )
        if user.email:
            EmailAddress.objects.create(
                user=user, email=user.email, verified=verified, primary=True
            )
        return user

    def login(self, client, username="user", password=PASSWORD):
        """POST the credentials and return the response.

        ``JWT_AUTH_HTTPONLY`` is on, so a successful login sets cookies instead of
        returning a token pair; the status code is what distinguishes the outcomes.
        """
        # Login sets authentication cookies, so it requires CSRF even before
        # authentication. Bootstrap the double-submit cookie like the SPA.
        if "csrftoken" not in client.cookies:
            client.get("/api/v1/health/live/")
        return client.post(
            BASE + "token/",
            {"username": username, "password": password},
            format="json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )

    def login_ok(self, client, username="user", password=PASSWORD):
        response = self.login(client, username, password)
        assert response.status_code == status.HTTP_200_OK, response.data
        return response
