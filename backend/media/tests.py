from rest_framework.test import APITestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status

User = get_user_model()


class MediaAPITests(APITestCase):
    def setUp(self):
        """
        Setup authentication and endpoints urls
        """
        self.user = User.objects.create_user(username="testuser", password="test1234")

        self.get_movie = reverse("get-movie")
        self.get_tvshow = reverse("get-tvshow")
        self.search_media = reverse("search")
        self.search_movie = reverse("search-movie")
        self.search_tv = reverse("search-tv")
        self.discover_movie = reverse("discover-movie")
        self.discover_tv = reverse("discover-tv")
        self.trending = reverse("trending")
        self.genres = reverse("genres")

    def test_get_movie(self):
        response = self.client.get(self.get_movie)
