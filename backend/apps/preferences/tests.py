from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from datetime import date
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, transaction
from django.test import (
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    skipUnlessDBFeature,
)
from django.urls import include, path, reverse
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.ai_gateway.models import Interaction
from apps.media.models import Media
from apps.preferences import cache as preference_cache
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


class PreferenceFixtures:
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(
            username="pref-first", password="Fixture!42"
        )
        self.other = User.objects.create_user(
            username="pref-second", password="Fixture!42"
        )
        self.movie = Media.objects.create(
            tmdb_id=101, media_type="movie", title="Movie"
        )
        self.tv = Media.objects.create(tmdb_id=202, media_type="tv", title="TV")


class PreferenceWriteContractTests(PreferenceFixtures, TestCase):
    def test_rating_event_and_ai_wire_values_are_unchanged(self):
        pref = MediaPreferenceService.set_rate(self.user, self.movie, 4.5)
        event = Activity.objects.get()
        interaction = Interaction.objects.get()
        self.assertEqual(pref.rate, 4.5)
        self.assertEqual(event.user_id, self.user.pk)
        self.assertEqual(event.event_type, EventType.MEDIA_RATED)
        self.assertEqual(
            event.properties,
            {
                "media_id": self.movie.pk,
                "tmdb_id": 101,
                "media_type": "movie",
                "rating": 4.5,
            },
        )
        self.assertEqual(
            (
                interaction.user_id,
                interaction.tmdb_id,
                interaction.content_type,
                interaction.action,
                interaction.rating_value,
            ),
            (str(self.user.pk), 101, "movie", "rate", 9.0),
        )
        self.assertIsNotNone(pref.created_at)
        self.assertIsNotNone(pref.updated_at)

    def test_same_value_still_emits_one_event_per_write(self):
        first = MediaPreferenceService.set_rate(self.user, self.movie, 3.5)
        second = MediaPreferenceService.set_rate(self.user, self.movie, 3.5)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.created_at, second.created_at)
        self.assertGreaterEqual(second.updated_at, first.updated_at)
        self.assertEqual(Activity.objects.count(), 2)
        self.assertEqual(Interaction.objects.count(), 2)

    def test_removal_emits_activity_but_no_new_ai_action(self):
        MediaPreferenceService.set_rate(self.user, self.movie, 3)
        self.assertTrue(MediaPreferenceService.remove_rate(self.user, self.movie))
        event = Activity.objects.get(event_type=EventType.RATE_REMOVED)
        self.assertEqual(
            event.properties,
            {"media_id": self.movie.pk, "tmdb_id": 101, "media_type": "movie"},
        )
        self.assertEqual(Interaction.objects.count(), 1)
        self.assertFalse(MediaPreferenceService.remove_rate(self.user, self.movie))
        self.assertEqual(Activity.objects.count(), 2)

    def test_service_null_rating_remains_supported_and_is_not_forwarded(self):
        pref = MediaPreferenceService.set_rate(self.user, self.movie, None)
        self.assertIsNone(pref.rate)
        self.assertEqual(Activity.objects.get().properties["rating"], None)
        self.assertFalse(Interaction.objects.exists())
        self.assertEqual(
            MediaPreferenceService.media_stats(self.movie),
            {"average": None, "count": 0, "distribution": {}},
        )

    def test_invalid_direct_service_values_raise_domain_error_without_writes(self):
        for value in (0, 5.1, float("nan"), float("inf"), "bad", [], {}):
            with self.subTest(value=value), self.assertRaises(InvalidRateError):
                MediaPreferenceService.set_rate(self.user, self.movie, value)
        self.assertFalse(MediaPreference.objects.exists())
        self.assertFalse(Activity.objects.exists())
        self.assertFalse(Interaction.objects.exists())

    def test_bulk_rolls_back_preferences_activities_and_outbox(self):
        with self.assertRaises(InvalidRateError):
            MediaPreferenceService.bulk_set_rates(
                self.user, {self.movie: 4, self.tv: 6}
            )
        self.assertFalse(MediaPreference.objects.exists())
        self.assertFalse(Activity.objects.exists())
        self.assertFalse(Interaction.objects.exists())

    def test_failed_audit_rolls_back_rating(self):
        with (
            patch("apps.preferences.services.log", side_effect=RuntimeError("audit")),
            self.assertRaises(RuntimeError),
        ):
            MediaPreferenceService.set_rate(self.user, self.movie, 4)
        self.assertFalse(MediaPreference.objects.exists())

    def test_outer_rollback_reverts_all_domain_writes(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                MediaPreferenceService.set_rate(self.user, self.movie, 4)
                raise RuntimeError("rollback")
        self.assertFalse(MediaPreference.objects.exists())
        self.assertFalse(Activity.objects.exists())
        self.assertFalse(Interaction.objects.exists())

    def test_direct_bulk_signature_and_return_order_remain_supported(self):
        result = MediaPreferenceService.bulk_set_rates(
            self.user, {self.tv: 2.5, self.movie: 5}
        )
        self.assertEqual(
            [item.media_id for item in result], [self.tv.pk, self.movie.pk]
        )
        self.assertEqual([item.rate for item in result], [2.5, 5])


class PreferenceAPIContractTests(PreferenceFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def bulk(self, items):
        return self.client.post(
            reverse("preferences:bulk-set-rates"), {"items": items}, format="json"
        )

    def test_bulk_duplicates_keep_last_value_and_first_appearance_order(self):
        response = self.bulk(
            [
                {"media": self.tv.pk, "rate": 2},
                {"media": self.movie.pk, "rate": 3},
                {"media": self.tv.pk, "rate": 4.5},
            ]
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["media"] for row in response.data], [self.tv.pk, self.movie.pk]
        )
        self.assertEqual([row["rate"] for row in response.data], [4.5, 3])
        self.assertEqual(Activity.objects.count(), 2)
        self.assertEqual(Interaction.objects.count(), 2)

    def test_empty_bulk_returns_empty_list_without_events(self):
        response = self.bulk([])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])
        self.assertFalse(Activity.objects.exists())

    def test_missing_bulk_media_preserves_error_and_writes_nothing(self):
        response = self.bulk(
            [
                {"media": self.movie.pk, "rate": 4},
                {"media": "missing_tv", "rate": 5},
            ]
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {"error": "Media missing_tv not found."})
        self.assertFalse(MediaPreference.objects.exists())
        self.assertFalse(Activity.objects.exists())
        self.assertFalse(Interaction.objects.exists())

    def test_invalid_bulk_item_leaves_existing_rating_unchanged(self):
        MediaPreferenceService.set_rate(self.user, self.movie, 2)
        response = self.bulk(
            [
                {"media": self.movie.pk, "rate": 4},
                {"media": self.tv.pk, "rate": None},
            ]
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(MediaPreference.objects.get().rate, 2)
        self.assertEqual(Activity.objects.count(), 1)

    def test_single_missing_media_preserves_error_and_validation_precedence(self):
        url = reverse("preferences:set-rate", args=["missing_movie"])
        response = self.client.post(url, {"rate": "invalid"}, format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data, {"error": "Media not found."})

    def test_missing_rating_errors_remain_endpoint_specific(self):
        for route, method, message in (
            ("my-rate", "get", "No rating found."),
            ("delete-rate", "delete", "Rating not found."),
        ):
            response = getattr(self.client, method)(
                reverse("preferences:" + route, args=[self.movie.pk])
            )
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.data, {"error": message})

    def test_boundary_fractional_and_numeric_string_ratings_remain_accepted(self):
        url = reverse("preferences:set-rate", args=[self.movie.pk])
        for value in (1, 5, 2.25, "4.5"):
            response = self.client.post(url, {"rate": value}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["rate"], float(value))

    def test_http_null_missing_and_invalid_ratings_are_rejected(self):
        url = reverse("preferences:set-rate", args=[self.movie.pk])
        for payload in ({}, {"rate": None}, {"rate": "bad"}, {"rate": 0}, {"rate": 6}):
            response = self.client.post(url, payload, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertIn("rate", response.data)
        self.assertFalse(MediaPreference.objects.exists())

    def test_another_users_rating_is_not_visible_or_removed(self):
        MediaPreferenceService.set_rate(self.other, self.movie, 5)
        self.assertEqual(self.client.get(reverse("preferences:my-ratings")).data, [])
        self.assertEqual(
            self.client.get(
                reverse("preferences:my-rate", args=[self.movie.pk])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(
                reverse("preferences:delete-rate", args=[self.movie.pk])
            ).status_code,
            404,
        )
        self.client.post(
            reverse("preferences:set-rate", args=[self.movie.pk]),
            {"rate": 2},
            format="json",
        )
        self.assertEqual(MediaPreference.objects.get(user=self.other).rate, 5)
        self.assertEqual(MediaPreference.objects.get(user=self.user).rate, 2)

    def test_protected_routes_require_authentication(self):
        self.client.force_authenticate(None)
        for route, method, args in (
            ("set-rate", "post", [self.movie.pk]),
            ("delete-rate", "delete", [self.movie.pk]),
            ("my-rate", "get", [self.movie.pk]),
            ("my-ratings", "get", []),
            ("bulk-set-rates", "post", []),
            ("user-summary", "get", []),
        ):
            response = getattr(self.client, method)(
                reverse("preferences:" + route, args=args)
            )
            self.assertEqual(response.status_code, 401, route)

    def test_cookie_writes_require_csrf_and_accept_a_valid_token(self):
        browser = APIClient(enforce_csrf_checks=True)
        browser.cookies["access-token"] = str(AccessToken.for_user(self.user))
        browser.get("/api/v1/health/live/")
        url = reverse("preferences:set-rate", args=[self.movie.pk])
        self.assertEqual(browser.post(url, {"rate": 4}, format="json").status_code, 403)
        response = browser.post(
            url,
            {"rate": 4},
            format="json",
            HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_public_statistics_and_ranking_remain_public(self):
        self.client.force_authenticate(None)
        self.assertEqual(
            self.client.get(
                reverse("preferences:media-stats", args=[self.movie.pk])
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("preferences:top-rated")).status_code, 200
        )

    def test_query_defaults_zero_limit_and_negative_min_votes_remain_supported(self):
        MediaPreferenceService.set_rate(self.user, self.movie, 4)
        url = reverse("preferences:top-rated")
        self.assertEqual(len(self.client.get(url).data), 1)
        self.assertEqual(self.client.get(url, {"limit": 0}).data, [])
        self.assertEqual(len(self.client.get(url, {"min_votes": -1}).data), 1)

    def test_non_integer_query_preserves_existing_error_shape(self):
        for value in ("bad", "1.0", "", "1.5"):
            response = self.client.get(
                reverse("preferences:top-rated"), {"limit": value}
            )
            self.assertEqual(response.status_code, 400)
            self.assertEqual(
                response.data, {"error": "min_votes and limit must be integers."}
            )

    def test_negative_limit_is_a_validation_error_instead_of_server_error(self):
        response = self.client.get(reverse("preferences:top-rated"), {"limit": -1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("limit", response.data)

    def test_rendered_contract_has_standard_envelope_and_string_distribution_keys(self):
        MediaPreferenceService.set_rate(self.user, self.movie, 4.5)
        response = self.client.get(
            reverse("preferences:media-stats", args=[self.movie.pk])
        )
        document = response.json()
        self.assertTrue(document["success"])
        self.assertEqual(
            document["data"], {"average": 4.5, "count": 1, "distribution": {"4.5": 1}}
        )


class PreferenceCacheTests(PreferenceFixtures, TransactionTestCase):
    def test_stats_accessors_share_a_single_cached_payload_including_empty_average(
        self,
    ):
        with self.assertNumQueries(2):
            self.assertIsNone(MediaPreferenceService.average_rate(self.movie))
        with self.assertNumQueries(0):
            self.assertEqual(MediaPreferenceService.rate_count(self.movie), 0)
            self.assertEqual(MediaPreferenceService.rate_distribution(self.movie), {})

    def test_commit_refreshes_stats_summary_and_all_top_rated_variants(self):
        MediaPreferenceService.set_rate(self.user, self.movie, 2)
        MediaPreferenceService.media_stats(self.movie)
        MediaPreferenceService.user_preferences_summary(self.user)
        MediaPreferenceService.top_rated_media(min_votes=1, limit=1)
        MediaPreferenceService.top_rated_media(min_votes=2, limit=10)
        MediaPreferenceService.set_rate(self.user, self.movie, 5)
        self.assertEqual(MediaPreferenceService.media_stats(self.movie)["average"], 5)
        self.assertEqual(
            MediaPreferenceService.user_preferences_summary(self.user)["average_given"],
            5,
        )
        self.assertEqual(
            MediaPreferenceService.top_rated_media(min_votes=1, limit=1)[0].avg_rate, 5
        )
        MediaPreferenceService.set_rate(self.other, self.movie, 3)
        self.assertEqual(
            MediaPreferenceService.top_rated_media(min_votes=2, limit=10)[0].avg_rate, 4
        )
        MediaPreferenceService.remove_rate(self.user, self.movie)
        self.assertEqual(
            MediaPreferenceService.top_rated_media(min_votes=2, limit=10), []
        )
        self.assertEqual(MediaPreferenceService.rate_count(self.movie), 1)

    def test_invalidation_waits_for_outer_commit(self):
        MediaPreferenceService.media_stats(self.movie)
        generation_key = preference_cache._generation_key(f"media:{self.movie.pk}")
        before = cache.get(generation_key)
        with transaction.atomic():
            MediaPreferenceService.set_rate(self.user, self.movie, 4)
            self.assertEqual(cache.get(generation_key), before)
        self.assertNotEqual(cache.get(generation_key), before)

    def test_rollback_keeps_existing_cache_and_never_publishes_uncommitted_data(self):
        MediaPreferenceService.set_rate(self.user, self.movie, 2)
        self.assertEqual(MediaPreferenceService.average_rate(self.movie), 2)
        generation_key = preference_cache._generation_key(f"media:{self.movie.pk}")
        generation = cache.get(generation_key)
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                MediaPreferenceService.set_rate(self.user, self.movie, 5)
                self.assertEqual(MediaPreferenceService.average_rate(self.movie), 5)
                raise RuntimeError("rollback")
        self.assertEqual(cache.get(generation_key), generation)
        with self.assertNumQueries(0):
            self.assertEqual(MediaPreferenceService.average_rate(self.movie), 2)

    def test_transaction_read_on_cache_miss_does_not_publish_after_rollback(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                MediaPreferenceService.set_rate(self.user, self.movie, 5)
                self.assertEqual(MediaPreferenceService.average_rate(self.movie), 5)
                self.assertEqual(
                    MediaPreferenceService.user_preferences_summary(self.user)[
                        "total_rated"
                    ],
                    1,
                )
                self.assertEqual(len(MediaPreferenceService.top_rated_media()), 1)
                raise RuntimeError("rollback")
        self.assertIsNone(MediaPreferenceService.average_rate(self.movie))
        self.assertEqual(
            MediaPreferenceService.user_preferences_summary(self.user)["total_rated"], 0
        )
        self.assertEqual(MediaPreferenceService.top_rated_media(), [])

    def test_slow_reader_cannot_repopulate_current_generation_with_old_data(self):
        MediaPreferenceService.set_rate(self.user, self.movie, 2)

        def stale_fill(key, timeout, loader):
            value = loader()
            MediaPreferenceService.set_rate(self.user, self.movie, 5)
            cache.set(key, value, timeout)
            return value

        with patch("apps.preferences.cache.cached", side_effect=stale_fill):
            self.assertEqual(MediaPreferenceService.average_rate(self.movie), 2)
        self.assertEqual(MediaPreferenceService.average_rate(self.movie), 5)

    def test_bulk_invalidates_each_scope_once(self):
        with patch(
            "apps.preferences.cache.cache_set", wraps=preference_cache.cache_set
        ) as write:
            MediaPreferenceService.set_rates_from_items(
                self.user,
                [
                    {"media": self.movie.pk, "rate": 2},
                    {"media": self.tv.pk, "rate": 3},
                    {"media": self.movie.pk, "rate": 4},
                ],
            )
        self.assertEqual(write.call_count, 4)
        self.assertEqual(len({call.args[0] for call in write.call_args_list}), 4)

    def test_demo_data_media_invalidation_entry_point_still_refreshes_stats_and_top(
        self,
    ):
        MediaPreferenceService.set_rate(self.user, self.movie, 2)
        MediaPreferenceService.media_stats(self.movie)
        MediaPreferenceService.top_rated_media()
        MediaPreference.objects.filter(media=self.movie).update(rate=5)
        MediaPreferenceService._invalidate_media(self.movie.pk)
        self.assertEqual(MediaPreferenceService.average_rate(self.movie), 5)
        self.assertEqual(MediaPreferenceService.top_rated_media()[0].avg_rate, 5)

    def test_cache_failure_falls_back_to_database_for_reads_and_writes(self):
        with (
            patch("core.cache.cache.get", side_effect=ConnectionError("offline")),
            patch("core.cache.cache.set", side_effect=ConnectionError("offline")),
        ):
            MediaPreferenceService.set_rate(self.user, self.movie, 4)
            self.assertEqual(MediaPreferenceService.average_rate(self.movie), 4)
            self.assertEqual(
                MediaPreferenceService.user_preferences_summary(self.user)[
                    "total_rated"
                ],
                1,
            )
            self.assertEqual(len(MediaPreferenceService.top_rated_media()), 1)

    def test_nullable_rows_are_excluded_and_summary_rounding_is_preserved(self):
        MediaPreferenceService.set_rate(self.user, self.movie, None)
        MediaPreferenceService.set_rate(self.user, self.tv, 3.456)
        self.assertEqual(
            MediaPreferenceService.user_preferences_summary(self.user),
            {"total_rated": 1, "average_given": 3.46},
        )
        self.assertIsNone(MediaPreferenceService.average_rate(self.movie))
        self.assertEqual(MediaPreferenceService.rate_distribution(self.tv), {3.456: 1})


class PreferenceConcurrencyTests(PreferenceFixtures, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_parallel_upserts_keep_one_rating_and_both_activities(self):
        barrier = Barrier(2)

        def write(rate):
            close_old_connections()
            try:
                user = User.objects.get(pk=self.user.pk)
                media = Media.objects.get(pk=self.movie.pk)
                barrier.wait(timeout=10)
                return MediaPreferenceService.set_rate(user, media, rate).pk
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(write, (2, 5)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(MediaPreference.objects.count(), 1)
        self.assertEqual(Activity.objects.count(), 2)
        self.assertEqual(Interaction.objects.count(), 2)
        self.assertEqual(
            MediaPreferenceService.average_rate(self.movie),
            MediaPreference.objects.get().rate,
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_parallel_users_keep_their_own_ratings_and_outbox_identity(self):
        barrier = Barrier(2)

        def write(item):
            user_id, rate = item
            close_old_connections()
            try:
                user = User.objects.get(pk=user_id)
                media = Media.objects.get(pk=self.movie.pk)
                barrier.wait(timeout=10)
                MediaPreferenceService.set_rate(user, media, rate)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            list(executor.map(write, ((self.user.pk, 2), (self.other.pk, 5))))
        self.assertEqual(
            dict(MediaPreference.objects.values_list("user_id", "rate")),
            {self.user.pk: 2, self.other.pk: 5},
        )
        self.assertEqual(
            dict(Interaction.objects.values_list("user_id", "rating_value")),
            {str(self.user.pk): 4, str(self.other.pk): 10},
        )


class PreferenceSchemaTests(SimpleTestCase):
    def test_scoped_schema_is_valid_and_documents_all_eight_operations(self):
        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator(
                patterns=[path("api/v1/preferences/", include("apps.preferences.urls"))]
            ).get_schema(request=None, public=True)
        self.assertEqual(diagnostics.getvalue(), "")
        validate_schema(schema)
        self.assertEqual(len(schema["paths"]), 8)
        for route, methods in schema["paths"].items():
            for operation in methods.values():
                for parameter in operation.get("parameters", []):
                    if parameter["name"] == "media_id":
                        self.assertEqual(parameter["schema"]["type"], "string", route)
        query = schema["paths"]["/api/v1/preferences/media/top-rated/"]["get"][
            "parameters"
        ]
        parameters = {item["name"]: item["schema"] for item in query}
        self.assertEqual(parameters["limit"]["default"], 10)
        self.assertEqual(parameters["limit"]["minimum"], 0)
        self.assertEqual(parameters["min_votes"]["default"], 1)
        self.assertNotIn("maximum", parameters["limit"])
        self.assertNotIn("minimum", parameters["min_votes"])
