"""Django admin login must survive the session-cookie configuration.

Admin authenticates with the same Django session the allauth OAuth exchange
uses. If SESSION_COOKIE_PATH ever stops covering /admin/ again, the login
POST succeeds server-side and the session then evaporates on the redirect --
the form just redisplays with no error. This pins the round trip: the login
must set a session cookie valid for /admin/, and that cookie must open the
index.
"""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase


class AdminSessionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.username = "admin-probe"
        self.password = "probe-password-123"
        get_user_model().objects.create_superuser(
            username=self.username,
            email="admin-probe@test.dev",
            password=self.password,
        )

    def test_admin_login_round_trip_sticks(self):
        login = self.client.post(
            "/admin/login/",
            {"username": self.username, "password": self.password},
            follow=False,
        )
        self.assertEqual(login.status_code, 302)
        session_cookie = login.cookies.get("sessionid")
        self.assertIsNotNone(session_cookie, "login must set a session cookie")
        self.assertEqual(
            session_cookie["path"],
            "/",
            "session cookie must be sent to /admin/ or the login evaporates",
        )
        index = self.client.get("/admin/")
        self.assertEqual(index.status_code, 200)
