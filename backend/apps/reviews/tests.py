from datetime import date

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from django.contrib.auth import get_user_model
from apps.media.models import Media
from apps.reviews.models import Review

User = get_user_model()


class ReviewAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="test1234", display_name="Test User"
        )
        self.other_user = User.objects.create_user(
            username="otheruser", password="test1234", display_name="Other User"
        )
        self.client = APIClient()

        self.media = Media.objects.create(
            tmdb_id=1,
            media_type="movie",
            title="Test Movie",
            overview="Test overview",
            poster_path="https://example.com/poster.jpg",
            backdrop_path="https://example.com/backdrop.jpg",
            release_date=date(2024, 1, 1),
            vote_average=7.5,
        )
        self.media2 = Media.objects.create(
            tmdb_id=2,
            media_type="movie",
            title="Test Movie 2",
            overview="Test overview 2",
            poster_path="https://example.com/poster2.jpg",
            backdrop_path="https://example.com/backdrop2.jpg",
            release_date=date(2024, 2, 1),
            vote_average=8.0,
        )

        self.create_url = reverse("create-review")
        self.list_reviews_url = lambda tmdb_id: reverse(
            "list-reviews", args=[tmdb_id]
        )
        self.list_user_reviews_url = reverse(
            "list-user-reviews", args=["testuser"]
        )
        self.detail_url = lambda pk: reverse("get-review-by-id", args=[pk])

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self._get_token(self.user)}")

    def _get_token(self, user):
        from rest_framework_simplejwt.tokens import AccessToken
        return str(AccessToken.for_user(user))

    def test_create_review_authenticated(self):
        response = self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 5, "content": "Great movie!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Review.objects.filter(user=self.user, media=self.media).exists())

    def test_create_review_duplicate_returns_400(self):
        self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 5, "content": "Great movie!"},
            format="json",
        )
        response = self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 4, "content": "Another review"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_review_unauthenticated_returns_401(self):
        self.client.credentials()
        response = self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 5, "content": "Great movie!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_create_review_missing_fields(self):
        response = self.client.post(
            self.create_url,
            {"rating": 5},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_review_different_media_allowed(self):
        self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 5, "content": "Great!"},
            format="json",
        )
        response = self.client.post(
            self.create_url,
            {"media": self.media2.pk, "rating": 4, "content": "Good!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_list_reviews_for_media(self):
        self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 5, "content": "Great!"},
            format="json",
        )
        response = self.client.get(self.list_reviews_url(self.media.tmdb_id))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)

    def test_list_reviews_no_reviews(self):
        response = self.client.get(self.list_reviews_url(self.media2.tmdb_id))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 0)

    def test_list_reviews_ordered_by_created_at(self):
        self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 5, "content": "First"},
            format="json",
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self._get_token(self.other_user)}"
        )
        self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 4, "content": "Second"},
            format="json",
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self._get_token(self.user)}"
        )
        response = self.client.get(self.list_reviews_url(self.media.tmdb_id))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data["results"]
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["content"], "Second")
        self.assertEqual(data[1]["content"], "First")

    def test_list_user_reviews(self):
        self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 5, "content": "Great!"},
            format="json",
        )
        response = self.client.get(self.list_user_reviews_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)

    def test_list_user_reviews_no_reviews(self):
        response = self.client.get(
            reverse("list-user-reviews", args=["otheruser"])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 0)

    def test_get_review(self):
        review = Review.objects.create(
            user=self.user, media=self.media, content="Test review", rating=5
        )
        response = self.client.get(self.detail_url(review.pk))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["content"], "Test review")

    def test_get_review_not_found(self):
        response = self.client.get(self.detail_url(9999))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_update_own_review(self):
        review = Review.objects.create(
            user=self.user, media=self.media, content="Old content", rating=3
        )
        response = self.client.patch(
            self.detail_url(review.pk),
            {"content": "New content", "rating": 5},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        review.refresh_from_db()
        self.assertEqual(review.content, "New content")
        self.assertEqual(review.rating, 5)

    def test_update_another_users_review_returns_403(self):
        review = Review.objects.create(
            user=self.other_user, media=self.media, content="Their review", rating=4
        )
        response = self.client.patch(
            self.detail_url(review.pk),
            {"content": "Hacked"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_own_review(self):
        review = Review.objects.create(
            user=self.user, media=self.media, content="To delete", rating=3
        )
        response = self.client.delete(self.detail_url(review.pk))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Review.objects.filter(pk=review.pk).exists())

    def test_delete_another_users_review_returns_403(self):
        review = Review.objects.create(
            user=self.other_user, media=self.media, content="Their review", rating=4
        )
        response = self.client.delete(self.detail_url(review.pk))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Review.objects.filter(pk=review.pk).exists())

    def test_update_review_invalid_data(self):
        review = Review.objects.create(
            user=self.user, media=self.media, content="Test", rating=3
        )
        response = self.client.patch(
            self.detail_url(review.pk),
            {"rating": 99},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unique_user_media_constraint(self):
        self.client.post(
            self.create_url,
            {"media": self.media.pk, "rating": 5, "content": "First"},
            format="json",
        )
        with self.assertRaises(Exception):
            Review.objects.create(
                user=self.user, media=self.media, content="Duplicate", rating=4
            )

    def test_review_serializer_user_returns_dict(self):
        review = Review.objects.create(
            user=self.user, media=self.media, content="Test", rating=5
        )
        from apps.reviews.serializers import ReviewSerializer
        serialized = ReviewSerializer(review).data
        self.assertIsInstance(serialized["user"], dict)
        self.assertEqual(serialized["user"]["username"], self.user.username)
        self.assertIn("id", serialized["user"])
        self.assertIn("username", serialized["user"])
        self.assertIn("avatar", serialized["user"])