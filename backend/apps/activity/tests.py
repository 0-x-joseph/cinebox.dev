from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.middleware import SessionMiddleware
from rest_framework.test import APIRequestFactory, APITestCase

from apps.activity.choices import EventType

# from apps.activity.models import Activity
from apps.activity.services import log_with_req

User = get_user_model()


class ActivityServiceTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="test", password="test1234")
        self.factory = APIRequestFactory()

    def test_log_with_req(self):
        request = self.factory.get("/api/v1/media/search/breaking")

        # 2. Instantiate and process the request through SessionMiddleware
        middleware = SessionMiddleware(get_response=lambda r: None)
        middleware.process_request(request)

        # 3. Save the session so it generates a session_key
        request.session.save()
        request.user = self.user

        act = log_with_req(request, EventType.MOVIE_VIEW, {"dummy-data": "dumpass"})

        self.assertIs(act.event_type, EventType.MOVIE_VIEW)
        self.assertIs(act.session, request.session.session_key)
        self.assertEqual(act.context["path"], "/api/v1/media/search/breaking")
        self.assertIs(act.user, self.user)

    def test_log_with_req_anonymous(self):
        request = self.factory.get("/api/v1/media/search/breaking")

        middleware = SessionMiddleware(get_response=lambda r: None)
        middleware.process_request(request)
        request.session.save()
        request.user = AnonymousUser()

        act = log_with_req(request, EventType.MOVIE_VIEW, {"dummy-data": "dumpass"})

        self.assertIs(act.event_type, EventType.MOVIE_VIEW)
        self.assertIsNone(act.user)
        self.assertIs(act.session, request.session.session_key)
