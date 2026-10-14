from datetime import date

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.media.models import Media
from apps.preferences.exceptions import InvalidRateError, MediaPreferenceNotFound
from apps.preferences.models import MediaPreference
from apps.preferences.services import MediaPreferenceService

User = get_user_model()


class MediaPreferenceModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="testpassword123"
        )
        self.media = Media.objects.create(
            tmdb_id=101,
            media_type=Media.MediaTypeChoices.MOVIE,
            title="Inception",
            release_date=date(2010, 7, 16),
        )
        cache.clear()

    def test_create_media_preference(self):
        pref = MediaPreference.objects.create(
            user=self.user,
            media=self.media,
            rate=4.5,
        )
        self.assertEqual(pref.user, self.user)
        self.assertEqual(pref.media, self.media)
        self.assertEqual(pref.rate, 4.5)
        self.assertIsNotNone(pref.created_at)
        self.assertIsNotNone(pref.updated_at)

    def test_unique_user_media_constraint(self):
        MediaPreference.objects.create(
            user=self.user,
            media=self.media,
            rate=4.0,
        )
        with self.assertRaises(IntegrityError):
            MediaPreference.objects.create(
                user=self.user,
                media=self.media,
                rate=5.0,
            )

    def test_rate_validators(self):
        pref_low = MediaPreference(user=self.user, media=self.media, rate=0.5)
        with self.assertRaises(ValidationError):
            pref_low.full_clean()

        pref_high = MediaPreference(user=self.user, media=self.media, rate=5.5)
        with self.assertRaises(ValidationError):
            pref_high.full_clean()


class MediaPreferenceServiceTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.user2 = User.objects.create_user(
            username="bob", password="testpassword123"
        )
        self.media1 = Media.objects.create(
            tmdb_id=201,
            media_type=Media.MediaTypeChoices.MOVIE,
            title="The Matrix",
        )
        self.media2 = Media.objects.create(
            tmdb_id=202,
            media_type=Media.MediaTypeChoices.TV,
            title="Dark",
        )
        cache.clear()

    def test_set_rate_creates_new(self):
        pref = MediaPreferenceService.set_rate(self.user1, self.media1, 4.5)
        self.assertEqual(pref.rate, 4.5)
        self.assertEqual(MediaPreference.objects.count(), 1)

    def test_set_rate_updates_existing(self):
        MediaPreferenceService.set_rate(self.user1, self.media1, 3.0)
        updated = MediaPreferenceService.set_rate(self.user1, self.media1, 5.0)
        self.assertEqual(updated.rate, 5.0)
        self.assertEqual(MediaPreference.objects.count(), 1)

    def test_set_rate_invalid_raises(self):
        with self.assertRaises(InvalidRateError):
            MediaPreferenceService.set_rate(self.user1, self.media1, 0.9)
        with self.assertRaises(InvalidRateError):
            MediaPreferenceService.set_rate(self.user1, self.media1, 5.1)

    def test_remove_rate(self):
        MediaPreferenceService.set_rate(self.user1, self.media1, 4.0)
        deleted = MediaPreferenceService.remove_rate(self.user1, self.media1)
        self.assertTrue(deleted)
        self.assertEqual(MediaPreference.objects.count(), 0)

        # Removing again returns False
        deleted_again = MediaPreferenceService.remove_rate(self.user1, self.media1)
        self.assertFalse(deleted_again)

    def test_get_rate(self):
        MediaPreferenceService.set_rate(self.user1, self.media1, 4.0)
        pref = MediaPreferenceService.get_rate(self.user1, self.media1)
        self.assertEqual(pref.rate, 4.0)

        with self.assertRaises(MediaPreferenceNotFound):
            MediaPreferenceService.get_rate(self.user2, self.media1)

    def test_get_rate_or_none(self):
        self.assertIsNone(
            MediaPreferenceService.get_rate_or_none(self.user1, self.media1)
        )
        MediaPreferenceService.set_rate(self.user1, self.media1, 4.0)
        pref = MediaPreferenceService.get_rate_or_none(self.user1, self.media1)
        self.assertIsNotNone(pref)
        self.assertEqual(pref.rate, 4.0)

    def test_bulk_set_rates(self):
        media_rates = {
            self.media1: 4.5,
            self.media2: 3.5,
        }
        prefs = MediaPreferenceService.bulk_set_rates(self.user1, media_rates)
        self.assertEqual(len(prefs), 2)
        self.assertEqual(MediaPreference.objects.filter(user=self.user1).count(), 2)

    def test_list_by_user(self):
        MediaPreferenceService.set_rate(self.user1, self.media1, 4.0)
        MediaPreferenceService.set_rate(self.user1, self.media2, 5.0)
        MediaPreferenceService.set_rate(self.user2, self.media1, 3.0)

        user1_ratings = MediaPreferenceService.list_by_user(self.user1)
        self.assertEqual(user1_ratings.count(), 2)

    def test_list_by_media(self):
        MediaPreferenceService.set_rate(self.user1, self.media1, 4.0)
        MediaPreferenceService.set_rate(self.user2, self.media1, 2.0)

        media_ratings = MediaPreferenceService.list_by_media(self.media1)
        self.assertEqual(media_ratings.count(), 2)

    def test_average_rate_and_count(self):
        self.assertIsNone(MediaPreferenceService.average_rate(self.media1))
        self.assertEqual(MediaPreferenceService.rate_count(self.media1), 0)

        MediaPreferenceService.set_rate(self.user1, self.media1, 4.0)
        MediaPreferenceService.set_rate(self.user2, self.media1, 2.0)

        self.assertEqual(MediaPreferenceService.average_rate(self.media1), 3.0)
        self.assertEqual(MediaPreferenceService.rate_count(self.media1), 2)

    def test_rate_distribution(self):
        MediaPreferenceService.set_rate(self.user1, self.media1, 4.0)
        MediaPreferenceService.set_rate(self.user2, self.media1, 4.0)

        dist = MediaPreferenceService.rate_distribution(self.media1)
        self.assertEqual(dist.get(4.0), 2)

    def test_top_rated_media(self):
        # media1 gets 4.0
        MediaPreferenceService.set_rate(self.user1, self.media1, 4.0)
        # media2 gets 5.0
        MediaPreferenceService.set_rate(self.user1, self.media2, 5.0)

        top = list(MediaPreferenceService.top_rated_media(min_votes=1, limit=10))
        self.assertEqual(len(top), 2)
        self.assertEqual(top[0].id, self.media2.id)
        self.assertEqual(top[1].id, self.media1.id)

    def test_user_preferences_summary(self):
        summary_empty = MediaPreferenceService.user_preferences_summary(self.user1)
        self.assertEqual(summary_empty["total_rated"], 0)
        self.assertIsNone(summary_empty["average_given"])

        MediaPreferenceService.set_rate(self.user1, self.media1, 4.0)
        MediaPreferenceService.set_rate(self.user1, self.media2, 5.0)

        summary = MediaPreferenceService.user_preferences_summary(self.user1)
        self.assertEqual(summary["total_rated"], 2)
        self.assertEqual(summary["average_given"], 4.5)


class MediaPreferenceAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="charlie", password="testpassword123"
        )
        self.other_user = User.objects.create_user(
            username="david", password="testpassword123"
        )
        self.client = APIClient()

        self.media1 = Media.objects.create(
            tmdb_id=301,
            media_type=Media.MediaTypeChoices.MOVIE,
            title="Interstellar",
        )
        self.media2 = Media.objects.create(
            tmdb_id=302,
            media_type=Media.MediaTypeChoices.TV,
            title="Stranger Things",
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self._get_token(self.user)}"
        )
        cache.clear()

    def _get_token(self, user):
        return str(AccessToken.for_user(user))

    # --- set_rate_view ---

    def test_set_rate_unauthenticated(self):
        self.client.credentials()
        url = reverse("preferences:set-rate", args=[self.media1.id])
        res = self.client.post(url, {"rate": 4.5}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_set_rate_success(self):
        url = reverse("preferences:set-rate", args=[self.media1.id])
        res = self.client.post(url, {"rate": 4.5}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["media"], self.media1.id)
        self.assertEqual(res.data["rate"], 4.5)
        self.assertEqual(res.data["media_title"], "Interstellar")

    def test_set_rate_updates_existing(self):
        url = reverse("preferences:set-rate", args=[self.media1.id])
        self.client.post(url, {"rate": 3.0}, format="json")
        res = self.client.post(url, {"rate": 5.0}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["rate"], 5.0)
        self.assertEqual(MediaPreference.objects.filter(user=self.user).count(), 1)

    def test_set_rate_invalid_bounds(self):
        url = reverse("preferences:set-rate", args=[self.media1.id])
        res_low = self.client.post(url, {"rate": 0.5}, format="json")
        self.assertEqual(res_low.status_code, status.HTTP_400_BAD_REQUEST)

        res_high = self.client.post(url, {"rate": 5.5}, format="json")
        self.assertEqual(res_high.status_code, status.HTTP_400_BAD_REQUEST)

    def test_set_rate_nonexistent_media(self):
        url = reverse("preferences:set-rate", args=["9999_movie"])
        res = self.client.post(url, {"rate": 4.0}, format="json")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # --- delete_rate_view ---

    def test_delete_rate_unauthenticated(self):
        self.client.credentials()
        url = reverse("preferences:delete-rate", args=[self.media1.id])
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_delete_rate_success(self):
        MediaPreferenceService.set_rate(self.user, self.media1, 4.0)
        url = reverse("preferences:delete-rate", args=[self.media1.id])
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(
            MediaPreference.objects.filter(user=self.user, media=self.media1).exists()
        )

    def test_delete_rate_not_found(self):
        url = reverse("preferences:delete-rate", args=[self.media1.id])
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_delete_rate_nonexistent_media(self):
        url = reverse("preferences:delete-rate", args=["nonexistent_movie"])
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # --- my_rate_for_media_view ---

    def test_my_rate_unauthenticated(self):
        self.client.credentials()
        url = reverse("preferences:my-rate", args=[self.media1.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_my_rate_success(self):
        MediaPreferenceService.set_rate(self.user, self.media1, 4.5)
        url = reverse("preferences:my-rate", args=[self.media1.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["rate"], 4.5)

    def test_my_rate_not_found(self):
        url = reverse("preferences:my-rate", args=[self.media1.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # --- my_ratings_view ---

    def test_my_ratings_list(self):
        MediaPreferenceService.set_rate(self.user, self.media1, 4.0)
        MediaPreferenceService.set_rate(self.user, self.media2, 5.0)

        url = reverse("preferences:my-ratings")
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 2)

    def test_my_ratings_empty(self):
        url = reverse("preferences:my-ratings")
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data, [])

    # --- bulk_set_rates_view ---

    def test_bulk_set_rates_success(self):
        url = reverse("preferences:bulk-set-rates")
        payload = {
            "items": [
                {"media": self.media1.id, "rate": 5.0},
                {"media": self.media2.id, "rate": 4.0},
            ]
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 2)
        self.assertEqual(MediaPreference.objects.filter(user=self.user).count(), 2)

    def test_bulk_set_rates_invalid_media(self):
        url = reverse("preferences:bulk-set-rates")
        payload = {
            "items": [
                {"media": "missing_movie", "rate": 4.0},
            ]
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    # --- user_summary_view ---

    def test_user_summary(self):
        MediaPreferenceService.set_rate(self.user, self.media1, 4.0)
        MediaPreferenceService.set_rate(self.user, self.media2, 5.0)

        url = reverse("preferences:user-summary")
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["total_rated"], 2)
        self.assertEqual(res.data["average_given"], 4.5)

    # --- media_rate_stats_view ---

    def test_media_rate_stats_public(self):
        self.client.credentials()  # Anonymous
        MediaPreferenceService.set_rate(self.user, self.media1, 4.0)
        MediaPreferenceService.set_rate(self.other_user, self.media1, 5.0)

        url = reverse("preferences:media-stats", args=[self.media1.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["average"], 4.5)
        self.assertEqual(res.data["count"], 2)
        self.assertEqual(res.data["distribution"], {"4.0": 1, "5.0": 1})

    # --- top_rated_media_view ---

    def test_top_rated_media_public(self):
        self.client.credentials()  # Anonymous
        MediaPreferenceService.set_rate(self.user, self.media1, 4.0)
        MediaPreferenceService.set_rate(self.user, self.media2, 5.0)

        url = reverse("preferences:top-rated")
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 2)
        self.assertEqual(res.data[0]["id"], self.media2.id)
        self.assertEqual(res.data[0]["avg_rate"], 5.0)

    def test_top_rated_media_params(self):
        self.client.credentials()
        MediaPreferenceService.set_rate(self.user, self.media1, 4.0)

        url = reverse("preferences:top-rated") + "?min_votes=2"
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 0)

        invalid_url = reverse("preferences:top-rated") + "?limit=invalid"
        res_invalid = self.client.get(invalid_url)
        self.assertEqual(res_invalid.status_code, status.HTTP_400_BAD_REQUEST)
