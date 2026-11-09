from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from datetime import timedelta
from io import StringIO
from threading import Barrier, Event
from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.test.testcases import skipUnlessDBFeature
from django.urls import include, path, reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.media.models import Media
from apps.social.models import Block, Follow
from apps.users.models import User
from apps.watchlists.admin import WatchlistAdmin, WatchlistItemAdmin
from apps.watchlists.managers import WatchlistItemQuerySet, WatchlistQuerySet
from apps.watchlists.models import Watchlist, WatchlistItem
from apps.watchlists.serializers import (
    PublicWatchlistsQuerySerializer,
    TrendingWatchlistsQuerySerializer,
    WatchlistDetailSerializer,
    WatchlistItemSerializer,
    WatchlistSerializer,
)
from apps.watchlists.services import CACHE_PREFIX, WatchlistService
from core.cache import namespace_key, namespaced_cache_key


def _auth(client, user):
    token = str(AccessToken.for_user(user))
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")


def watchlist_payload(**overrides):
    data = {
        "id": 1,
        "name": "My Watchlist",
        "visibility": "private",
        "description": "",
        "is_default": False,
    }
    data.update(overrides)
    return data


def watchlist_detail_payload(**overrides):
    data = {
        "id": 1,
        "name": "My Watchlist",
        "visibility": "private",
        "description": "",
        "is_default": False,
        "owner_username": "testuser",
        "item_count": 0,
        "visibility_label": "Private",
    }
    data.update(overrides)
    return data


def item_payload(**overrides):
    data = {
        "id": 1,
        "media": "550_movie",
        "media_title": "Fight Club",
        "media_poster": None,
        "status": "plan_to_watch",
        "status_label": "Plan to Watch",
    }
    data.update(overrides)
    return data


class FakeWatchlistClient:
    pass


class WatchlistSerializerTests(TestCase):
    def test_watchlist_serializer_includes_id(self):
        user = User.objects.create_user(username="serialuser", password="pass")
        wl = Watchlist.objects.create(user=user, name="Test", visibility="private")
        data = WatchlistSerializer(wl).data
        self.assertIn("id", data)
        self.assertEqual(data["name"], "Test")

    def test_watchlist_item_serializer_includes_id(self):
        user = User.objects.create_user(username="serialuser2", password="pass")
        media = Media.objects.create(
            tmdb_id=550,
            media_type=Media.MediaTypeChoices.MOVIE,
            title="Test",
        )
        wl = Watchlist.objects.create(user=user, name="Test", visibility="private")
        item = WatchlistItem.objects.create(
            watchlist=wl, media=media, status="plan_to_watch"
        )
        data = WatchlistItemSerializer(item).data
        self.assertIn("id", data)
        self.assertEqual(data["media_title"], "Test")


class WatchlistServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
        self.media = Media.objects.create(
            tmdb_id=550,
            media_type=Media.MediaTypeChoices.MOVIE,
            title="Fight Club",
        )

    def test_create_watchlist(self):
        wl = WatchlistService.create_watchlist(
            user=self.user, name="My List", description="desc", visibility="public"
        )
        self.assertEqual(wl.name, "My List")
        self.assertEqual(wl.visibility, "public")
        self.assertTrue(Watchlist.objects.filter(id=wl.id).exists())

    def test_create_watchlist_duplicate_name(self):
        WatchlistService.create_watchlist(user=self.user, name="Same Name")
        with self.assertRaises(Exception):
            WatchlistService.create_watchlist(user=self.user, name="Same Name")

    def test_create_watchlist_invalid_visibility(self):
        with self.assertRaises(Exception) as cm:
            WatchlistService.create_watchlist(
                user=self.user, name="Bad", visibility="invalid"
            )
        self.assertIn("Invalid visibility", str(cm.exception))

    def test_update_watchlist(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Original")
        updated = WatchlistService.update_watchlist(
            user=self.user, watchlist_id=wl.id, name="Updated"
        )
        self.assertEqual(updated.name, "Updated")

    def test_update_watchlist_not_owner(self):
        other = User.objects.create_user(username="other", password="pass")
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        with self.assertRaises(Exception):
            WatchlistService.update_watchlist(
                user=other, watchlist_id=wl.id, name="Hacked"
            )

    def test_delete_watchlist(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="To Delete")
        result = WatchlistService.delete_watchlist(user=self.user, watchlist_id=wl.id)
        self.assertTrue(result)
        self.assertFalse(Watchlist.objects.filter(id=wl.id).exists())

    def test_delete_default_watchlist_fails(self):
        wl = WatchlistService.create_watchlist(
            user=self.user, name="Default", visibility="private"
        )
        WatchlistService.set_default_watchlist(user=self.user, watchlist_id=wl.id)
        with self.assertRaises(Exception):
            WatchlistService.delete_watchlist(user=self.user, watchlist_id=wl.id)

    def test_set_default_watchlist(self):
        wl1 = WatchlistService.create_watchlist(user=self.user, name="First")
        wl2 = WatchlistService.create_watchlist(user=self.user, name="Second")
        WatchlistService.set_default_watchlist(user=self.user, watchlist_id=wl2.id)
        wl1.refresh_from_db()
        wl2.refresh_from_db()
        self.assertFalse(wl1.is_default)
        self.assertTrue(wl2.is_default)

    def test_add_to_watchlist(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        item, created = WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id, status="watching"
        )
        self.assertTrue(created)
        self.assertEqual(item.status, "watching")
        self.assertTrue(WatchlistItem.objects.filter(id=item.id).exists())

    def test_add_to_watchlist_invalid_status(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        with self.assertRaises(Exception) as cm:
            WatchlistService.add_to_watchlist(
                user=self.user, media=self.media, watchlist_id=wl.id, status="invalid"
            )
        self.assertIn("Invalid status", str(cm.exception))

    def test_add_to_watchlist_duplicate(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        item, created = WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        self.assertFalse(created)
        self.assertEqual(
            WatchlistItem.objects.filter(watchlist=wl, media=self.media).count(), 1
        )

    def test_remove_from_watchlist(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        removed = WatchlistService.remove_from_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        self.assertTrue(removed)

    def test_update_item_status(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        item = WatchlistService.update_item_status(
            user=self.user, media=self.media, status="completed", watchlist_id=wl.id
        )
        self.assertEqual(item.status, "completed")

    def test_update_item_status_invalid(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        with self.assertRaises(Exception) as cm:
            WatchlistService.update_item_status(
                user=self.user, media=self.media, status="invalid", watchlist_id=wl.id
            )
        self.assertIn("Invalid status", str(cm.exception))

    def test_move_item(self):
        wl1 = WatchlistService.create_watchlist(user=self.user, name="Source")
        wl2 = WatchlistService.create_watchlist(user=self.user, name="Dest")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl1.id
        )
        item = WatchlistService.move_item_to_watchlist(
            user=self.user,
            media=self.media,
            from_watchlist_id=wl1.id,
            to_watchlist_id=wl2.id,
        )
        self.assertEqual(item.watchlist_id, wl2.id)
        self.assertFalse(
            WatchlistItem.objects.filter(watchlist=wl1, media=self.media).exists()
        )

    def test_get_user_watchlists(self):
        WatchlistService.create_watchlist(user=self.user, name="List 1")
        WatchlistService.create_watchlist(user=self.user, name="List 2")
        watchlists = WatchlistService.get_user_watchlists(self.user)
        self.assertEqual(len(watchlists), 3)
        names = {w.name for w in watchlists}
        self.assertIn("List 1", names)
        self.assertIn("List 2", names)

    def test_get_watchlist_detail_public(self):
        wl = WatchlistService.create_watchlist(
            user=self.user, name="Public", visibility="public"
        )
        other = User.objects.create_user(username="other", password="pass")
        detail = WatchlistService.get_watchlist_detail(wl.id, viewer=other)
        self.assertEqual(detail.id, wl.id)

    def test_get_watchlist_detail_private_no_access(self):
        wl = WatchlistService.create_watchlist(
            user=self.user, name="Private", visibility="private"
        )
        other = User.objects.create_user(username="other", password="pass")
        with self.assertRaises(Exception):
            WatchlistService.get_watchlist_detail(wl.id, viewer=other)

    def test_get_watchlist_detail_followers_only(self):
        from apps.social.models import Follow

        wl = WatchlistService.create_watchlist(
            user=self.user, name="Followers", visibility="followers_only"
        )
        other = User.objects.create_user(username="other", password="pass")
        Follow.objects.create(follower=other, following=self.user)
        detail = WatchlistService.get_watchlist_detail(wl.id, viewer=other)
        self.assertEqual(detail.id, wl.id)


class WatchlistAPIBase(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="testuser", password="testpass", email="test@test.com"
        )
        self.other = User.objects.create_user(
            username="otheruser", password="pass", email="other@test.com"
        )
        self.media = Media.objects.create(
            tmdb_id=550,
            media_type=Media.MediaTypeChoices.MOVIE,
            title="Fight Club",
        )
        _auth(self.client, self.user)


class WatchlistViewTests(WatchlistAPIBase):
    def test_create_watchlist(self):
        response = self.client.post(
            reverse("watchlists:user-watchlists", args=["testuser"]),
            {
                "name": "New List",
                "description": "desc",
                "visibility": "public",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("id", response.data)

    def test_create_watchlist_no_name(self):
        response = self.client.post(
            reverse("watchlists:user-watchlists", args=["testuser"]), {}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_watchlist_invalid_visibility(self):
        response = self.client.post(
            reverse("watchlists:user-watchlists", args=["testuser"]),
            {
                "name": "Bad",
                "visibility": "invalid_visibility",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_watchlist_for_other_user(self):
        response = self.client.post(
            reverse("watchlists:user-watchlists", args=["otheruser"]),
            {
                "name": "Hacked",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_get_user_watchlists(self):
        WatchlistService.create_watchlist(user=self.user, name="List 1")
        WatchlistService.create_watchlist(user=self.user, name="List 2")
        response = self.client.get(
            reverse("watchlists:user-watchlists", args=["testuser"])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # testuser has default (signal) + 2 created = 3; paginated
        self.assertEqual(len(response.data["results"]), 3)

    def test_get_my_watchlists(self):
        WatchlistService.create_watchlist(user=self.user, name="My List")
        response = self.client.get(reverse("watchlists:my-watchlists"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_watchlist_detail_get(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Detail Test")
        response = self.client.get(reverse("watchlists:watchlist-detail", args=[wl.id]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("id", response.data)
        self.assertIn("items", response.data)

    def test_watchlist_detail_private_no_access(self):
        wl = WatchlistService.create_watchlist(
            user=self.user, name="Private", visibility="private"
        )
        _auth(self.client, self.other)
        response = self.client.get(reverse("watchlists:watchlist-detail", args=[wl.id]))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_watchlist_detail_public_access(self):
        wl = WatchlistService.create_watchlist(
            user=self.user, name="Public", visibility="public"
        )
        _auth(self.client, self.other)
        response = self.client.get(reverse("watchlists:watchlist-detail", args=[wl.id]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_watchlist_patch(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Original")
        response = self.client.patch(
            reverse("watchlists:watchlist-detail", args=[wl.id]),
            {"name": "Updated"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Updated")

    def test_watchlist_patch_other_user(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Mine")
        _auth(self.client, self.other)
        response = self.client.patch(
            reverse("watchlists:watchlist-detail", args=[wl.id]),
            {"name": "Hacked"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_watchlist_delete(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="To Delete")
        response = self.client.delete(
            reverse("watchlists:watchlist-detail", args=[wl.id])
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_watchlist_delete_default_fails(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Default")
        WatchlistService.set_default_watchlist(user=self.user, watchlist_id=wl.id)
        response = self.client.delete(
            reverse("watchlists:watchlist-detail", args=[wl.id])
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_watchlist_delete_nonexistent(self):
        response = self.client.delete(
            reverse("watchlists:watchlist-detail", args=[99999])
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_set_default_watchlist(self):
        wl1 = WatchlistService.create_watchlist(user=self.user, name="First")
        wl2 = WatchlistService.create_watchlist(user=self.user, name="Second")
        WatchlistService.set_default_watchlist(user=self.user, watchlist_id=wl1.id)
        response = self.client.post(
            reverse("watchlists:watchlist-set-default", args=[wl2.id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["is_default"], True)

    def test_set_default_watchlist_other_user(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Mine")
        _auth(self.client, self.other)
        response = self.client.post(
            reverse("watchlists:watchlist-set-default", args=[wl.id])
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_add_item(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        response = self.client.post(
            reverse("watchlists:watchlist-add-item", args=[wl.id]),
            {"media_id": self.media.id, "status": "watching"},
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("item", response.data)
        self.assertEqual(response.data["created"], True)

    def test_add_item_no_media_id(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        response = self.client.post(
            reverse("watchlists:watchlist-add-item", args=[wl.id]),
            {},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_add_item_invalid_status(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        response = self.client.post(
            reverse("watchlists:watchlist-add-item", args=[wl.id]),
            {"media_id": self.media.id, "status": "invalid"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_add_item_to_other_user_watchlist(self):
        wl = WatchlistService.create_watchlist(user=self.other, name="Their List")
        response = self.client.post(
            reverse("watchlists:watchlist-add-item", args=[wl.id]),
            {"media_id": self.media.id},
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_add_item_nonexistent_watchlist(self):
        response = self.client.post(
            reverse("watchlists:watchlist-add-item", args=[99999]),
            {"media_id": self.media.id},
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_remove_item(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        response = self.client.delete(
            reverse("watchlists:watchlist-remove-item", args=[wl.id, self.media.id])
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_remove_item_from_other_watchlist(self):
        wl = WatchlistService.create_watchlist(user=self.other, name="Their List")
        WatchlistService.add_to_watchlist(
            user=self.other, media=self.media, watchlist_id=wl.id
        )
        response = self.client.delete(
            reverse("watchlists:watchlist-remove-item", args=[wl.id, self.media.id])
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_remove_item_not_found(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        other_media = Media.objects.create(
            tmdb_id=999, media_type=Media.MediaTypeChoices.MOVIE, title="Other"
        )
        response = self.client.delete(
            reverse("watchlists:watchlist-remove-item", args=[wl.id, other_media.id])
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_update_item_status(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        response = self.client.patch(
            reverse("watchlists:watchlist-update-status", args=[wl.id, self.media.id]),
            {"status": "completed"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "completed")

    def test_update_item_status_invalid(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        response = self.client.patch(
            reverse("watchlists:watchlist-update-status", args=[wl.id, self.media.id]),
            {"status": "invalid"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_item_status_other_user(self):
        wl = WatchlistService.create_watchlist(user=self.other, name="Their List")
        WatchlistService.add_to_watchlist(
            user=self.other, media=self.media, watchlist_id=wl.id
        )
        response = self.client.patch(
            reverse("watchlists:watchlist-update-status", args=[wl.id, self.media.id]),
            {"status": "completed"},
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_move_item(self):
        wl1 = WatchlistService.create_watchlist(user=self.user, name="Source")
        wl2 = WatchlistService.create_watchlist(user=self.user, name="Dest")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl1.id
        )
        response = self.client.post(
            reverse("watchlists:watchlist-move-item", args=[self.media.id]),
            {"from_watchlist_id": wl1.id, "to_watchlist_id": wl2.id},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "plan_to_watch")

    def test_move_item_to_other_user_watchlist(self):
        wl1 = WatchlistService.create_watchlist(user=self.user, name="Source")
        wl2 = WatchlistService.create_watchlist(user=self.other, name="Dest")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl1.id
        )
        response = self.client.post(
            reverse("watchlists:watchlist-move-item", args=[self.media.id]),
            {"from_watchlist_id": wl1.id, "to_watchlist_id": wl2.id},
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_toggle_watchlist_item_get(self):
        response = self.client.get(
            reverse("watchlists:watchlist-toggle-item", args=[self.media.id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["in_watchlist"], False)

    def test_toggle_watchlist_item_post(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        response = self.client.post(
            reverse("watchlists:watchlist-toggle-item", args=[self.media.id]),
            {"watchlist_id": wl.id, "status": "watching"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["in_watchlist"], True)

    def test_toggle_watchlist_item_toggle_off(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        response = self.client.post(
            reverse("watchlists:watchlist-toggle-item", args=[self.media.id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["in_watchlist"], False)

    def test_toggle_watchlist_item_invalid_status(self):
        response = self.client.post(
            reverse("watchlists:watchlist-toggle-item", args=[self.media.id]),
            {"status": "invalid"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_search_watchlists(self):
        WatchlistService.create_watchlist(user=self.user, name="Cool Movies")
        response = self.client.get(
            reverse("watchlists:search-user-watchlists", args=["testuser"]),
            {"q": "Cool"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)

    def test_search_watchlists_no_query(self):
        response = self.client.get(
            reverse("watchlists:search-user-watchlists", args=["testuser"])
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_search_in_watchlist(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        WatchlistService.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        response = self.client.get(
            reverse("watchlists:watchlist-search-in-watchlist", args=[wl.id]),
            {"q": "Fight"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)

    def test_search_in_watchlist_no_query(self):
        wl = WatchlistService.create_watchlist(user=self.user, name="Test")
        response = self.client.get(
            reverse("watchlists:watchlist-search-in-watchlist", args=[wl.id])
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_search_in_watchlist_no_access(self):
        wl = WatchlistService.create_watchlist(
            user=self.other, name="Private", visibility="private"
        )
        response = self.client.get(
            reverse("watchlists:watchlist-search-in-watchlist", args=[wl.id]),
            {"q": "test"},
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class WatchlistPaginationTests(WatchlistAPIBase):
    def test_public_watchlists_with_limit(self):
        response = self.client.get(
            reverse("watchlists:public-watchlists"), {"limit": "10"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_public_watchlists_invalid_limit(self):
        response = self.client.get(
            reverse("watchlists:public-watchlists"), {"limit": "abc"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_public_watchlists_negative_limit(self):
        response = self.client.get(
            reverse("watchlists:public-watchlists"), {"limit": "-1"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_trending_watchlists_with_days(self):
        response = self.client.get(
            reverse("watchlists:trending-watchlists"), {"days": "3", "limit": "5"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)


class WatchlistSerializerIdTests(TestCase):
    def test_watchlist_serializer_has_id_in_fields(self):
        from apps.watchlists.serializers import WatchlistSerializer

        serializer = WatchlistSerializer()
        self.assertIn("id", serializer.Meta.fields)

    def test_watchlist_item_serializer_has_id_in_fields(self):
        from apps.watchlists.serializers import WatchlistItemSerializer

        serializer = WatchlistItemSerializer()
        self.assertIn("id", serializer.Meta.fields)


class WatchlistMediaPosterPathTests(TestCase):
    def test_watchlist_item_serializer_uses_poster_path(self):
        user = User.objects.create_user(username="posteruser", password="pass")
        media = Media.objects.create(
            tmdb_id=550,
            media_type=Media.MediaTypeChoices.MOVIE,
            title="Test Movie",
            poster_path="https://example.com/poster.jpg",
        )
        wl = Watchlist.objects.create(user=user, name="Test", visibility="private")
        item = WatchlistItem.objects.create(
            watchlist=wl, media=media, status="plan_to_watch"
        )
        data = WatchlistItemSerializer(item).data
        self.assertIn("media_poster", data)
        self.assertEqual(data["media_poster"], "https://example.com/poster.jpg")


class WatchlistQuerySerializerTests(SimpleTestCase):
    def test_public_limit_preserves_legacy_fallbacks(self):
        for value in ("abc", "-1", "0", "", "1.5"):
            with self.subTest(value=value):
                serializer = PublicWatchlistsQuerySerializer(data={"limit": value})
                self.assertTrue(serializer.is_valid(), serializer.errors)
                self.assertEqual(serializer.validated_data, {"limit": 50})

    def test_trending_defaults_and_positive_values(self):
        for data, expected in (
            ({}, {"days": 7, "limit": 20}),
            ({"days": "bad", "limit": "-1"}, {"days": 7, "limit": 20}),
            ({"days": "3", "limit": "5"}, {"days": 3, "limit": 5}),
        ):
            with self.subTest(data=data):
                serializer = TrendingWatchlistsQuerySerializer(data=data)
                self.assertTrue(serializer.is_valid(), serializer.errors)
                self.assertEqual(serializer.validated_data, expected)


class WatchlistRefactorTests(WatchlistAPIBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.watchlist = WatchlistService.create_watchlist(
            self.user, "Regression", visibility="public"
        )

    def test_duplicate_add_preserves_status_and_logs_once(self):
        url = reverse("watchlists:watchlist-add-item", args=[self.watchlist.pk])
        first = self.client.post(url, {"media_id": self.media.pk, "status": "watching"})
        second = self.client.post(
            url, {"media_id": self.media.pk, "status": "completed"}
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.data["created"])
        self.assertEqual(second.data["item"]["status"], "watching")
        self.assertEqual(
            Activity.objects.filter(
                user=self.user, event_type=EventType.WATCHLIST_ITEM_ADDED
            ).count(),
            1,
        )

    def test_toggle_off_ignores_add_fields_and_removes_from_all_my_lists(self):
        other_list = WatchlistService.create_watchlist(self.user, "Another")
        for watchlist in (self.watchlist, other_list):
            WatchlistService.add_to_watchlist(self.user, self.media, watchlist.pk)
        response = self.client.post(
            reverse("watchlists:watchlist-toggle-item", args=[self.media.pk]),
            {"watchlist_id": "invalid", "status": "invalid"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"in_watchlist": False})
        self.assertFalse(
            WatchlistItem.objects.filter(
                watchlist__user=self.user, media=self.media
            ).exists()
        )
        event = Activity.objects.get(
            user=self.user, event_type=EventType.WATCHLIST_ITEM_REMOVED
        )
        self.assertCountEqual(
            event.properties["watchlist_id"], [self.watchlist.pk, other_list.pk]
        )

    def test_service_toggle_uses_default_list_and_logs_both_transitions(self):
        result = WatchlistService.toggle_watchlist_item(self.user, self.media)
        self.assertTrue(result["in_watchlist"])
        item = WatchlistItem.objects.get(pk=result["item_id"])
        self.assertTrue(item.watchlist.is_default)
        self.assertEqual(
            WatchlistService.toggle_watchlist_item(self.user, self.media),
            {"in_watchlist": False},
        )
        self.assertCountEqual(
            Activity.objects.filter(user=self.user)
            .exclude(event_type=EventType.WATCHLIST_CREATED)
            .values_list("event_type", flat=True),
            [EventType.WATCHLIST_ITEM_ADDED, EventType.WATCHLIST_ITEM_REMOVED],
        )

    def test_patch_null_fields_are_ignored(self):
        response = self.client.patch(
            reverse("watchlists:watchlist-detail", args=[self.watchlist.pk]),
            {"name": None, "description": None, "visibility": None},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.watchlist.refresh_from_db()
        self.assertEqual(self.watchlist.name, "Regression")
        self.assertEqual(self.watchlist.visibility, "public")
        event = Activity.objects.get(
            user=self.user, event_type=EventType.WATCHLIST_UPDATED
        )
        self.assertEqual(event.properties["changes"], [])

    def test_patch_validates_choices_without_mutating_the_watchlist(self):
        response = self.client.patch(
            reverse("watchlists:watchlist-detail", args=[self.watchlist.pk]),
            {"visibility": "invalid"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.watchlist.refresh_from_db()
        self.assertEqual(self.watchlist.visibility, "public")

    def test_oversized_name_returns_validation_error(self):
        response = self.client.post(
            reverse("watchlists:user-watchlists", args=[self.user.username]),
            {"name": "x" * 101},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)

    def test_non_object_request_body_returns_validation_error(self):
        response = self.client.post(
            reverse("watchlists:user-watchlists", args=[self.user.username]),
            [],
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_item_filter_allows_empty_status_and_rejects_unknown_status(self):
        WatchlistService.add_to_watchlist(self.user, self.media, self.watchlist.pk)
        url = reverse("watchlists:watchlist-items", args=[self.watchlist.pk])
        response = self.client.get(url, {"status": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(self.client.get(url, {"status": "invalid"}).status_code, 400)

    def test_missing_items_keep_the_existing_client_error_status(self):
        response = self.client.patch(
            reverse(
                "watchlists:watchlist-update-status",
                args=[self.watchlist.pk, self.media.pk],
            ),
            {"status": "completed"},
        )
        self.assertEqual(response.status_code, 400)

    def test_last_page_and_rendered_pagination_envelope_are_preserved(self):
        response = self.client.get(
            reverse("watchlists:my-watchlists"), {"page": "last", "page_size": 1}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNone(response.data["next"])
        payload = response.json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["meta"]["pagination"]["count"], 2)
        self.assertEqual(payload["data"][0]["id"], response.data["results"][0]["id"])

    def test_public_profile_collection_excludes_private_and_followers_only_lists(self):
        Follow.objects.create(follower=self.other, following=self.user)
        WatchlistService.create_watchlist(
            self.user, "Followers", visibility="followers_only"
        )
        WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        url = reverse("watchlists:user-public-watchlists", args=[self.user.username])
        for viewer in (self.user, self.other, None):
            with self.subTest(viewer=viewer):
                if viewer is None:
                    self.client.credentials()
                else:
                    _auth(self.client, viewer)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["count"], 1)
                self.assertEqual(response.data["results"][0]["id"], self.watchlist.pk)
                self.assertEqual(response.data["results"][0]["item_count"], 1)

    def test_private_profile_collection_is_owner_only(self):
        self.user.is_private = True
        self.user.save(update_fields=["is_private"])
        url = reverse("watchlists:user-public-watchlists", args=[self.user.username])
        self.assertEqual(self.client.get(url).status_code, 200)
        _auth(self.client, self.other)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.credentials()
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_profile_collection_denies_blocks_in_either_direction(self):
        _auth(self.client, self.other)
        url = reverse("watchlists:user-public-watchlists", args=[self.user.username])
        for blocker, blocked in ((self.user, self.other), (self.other, self.user)):
            with self.subTest(blocker=blocker):
                block = Block.objects.create(blocker=blocker, blocked=blocked)
                self.assertEqual(self.client.get(url).status_code, 403)
                block.delete()

    def test_unexpected_failures_use_the_central_safe_error_handler(self):
        with (
            patch.object(
                WatchlistService,
                "add_to_watchlist",
                side_effect=RuntimeError("internal-database-password"),
            ),
            patch("core.exceptions.logger") as logger,
        ):
            response = self.client.post(
                reverse("watchlists:watchlist-add-item", args=[self.watchlist.pk]),
                {"media_id": self.media.pk},
            )
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("internal-database-password", response.content.decode())
        logger.exception.assert_called_once()


class WatchlistSchemaTests(SimpleTestCase):
    def test_all_routes_and_methods_have_explicit_schemas(self):
        from drf_spectacular.generators import SchemaGenerator

        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator(
                patterns=[path("api/v1/watchlist/", include("apps.watchlists.urls"))]
            ).get_schema(request=None, public=True)
        self.assertEqual(diagnostics.getvalue(), "")
        operations = {
            (route, method): operation
            for route, methods in schema["paths"].items()
            for method, operation in methods.items()
            if method in {"get", "post", "patch", "delete"}
        }
        self.assertEqual(len(schema["paths"]), 17)
        self.assertEqual(len(operations), 21)
        for key, operation in operations.items():
            with self.subTest(operation=key):
                self.assertEqual(operation["tags"], ["Watchlists"])
                self.assertTrue(operation["summary"])
        detail = schema["paths"]["/api/v1/watchlist/{watchlist_id}/"]
        self.assertIn("requestBody", detail["patch"])
        self.assertNotIn("requestBody", detail["get"])
        self.assertNotIn("requestBody", detail["delete"])


class WatchlistFixtures:
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.owner = User.objects.create_user(username="list-owner")
        self.viewer = User.objects.create_user(username="list-viewer")
        self.media = Media.objects.create(
            tmdb_id=910001, media_type="movie", title="One"
        )
        self.other_media = Media.objects.create(
            tmdb_id=910002, media_type="movie", title="Two"
        )
        self.watchlist = Watchlist.objects.create(
            user=self.owner, name="Public collection", visibility="public"
        )


class WatchlistQuerySetTests(WatchlistFixtures, TestCase):
    def test_model_managers_expose_lazy_chainable_querysets(self):
        with self.assertNumQueries(0):
            lists = (
                Watchlist.objects.owned_by(self.owner)
                .visible_to(self.viewer)
                .containing(self.media)
                .search("Public")
                .with_item_count()
            )
            items = (
                WatchlistItem.objects.for_user(self.owner)
                .for_media(self.media)
                .search("One")
                .with_status("watching")
                .with_media()
            )
            self.assertIsInstance(lists, WatchlistQuerySet)
            self.assertIsInstance(items, WatchlistItemQuerySet)

    def test_membership_and_follower_filters_preserve_full_item_count(self):
        for media in (self.media, self.other_media):
            WatchlistItem.objects.create(watchlist=self.watchlist, media=media)
        Follow.objects.create(follower=self.viewer, following=self.owner)
        another = User.objects.create_user(username="another-follower")
        Follow.objects.create(follower=another, following=self.owner)
        for visibility in ("public", "followers_only"):
            self.watchlist.visibility = visibility
            self.watchlist.save(update_fields=["visibility"])
            with self.subTest(visibility=visibility), self.assertNumQueries(1):
                data = WatchlistSerializer(
                    WatchlistService.get_watchlists_containing(self.media, self.viewer),
                    many=True,
                ).data
                self.assertEqual(len(data), 1)
                self.assertEqual(data[0]["item_count"], 2)

    def test_live_reads_do_not_use_namespace_cache(self):
        with patch("apps.watchlists.services.cached_namespace") as cached:
            self.assertEqual(len(WatchlistService.get_user_watchlists(self.owner)), 2)
            self.assertEqual(
                len(WatchlistService.get_watchlists_containing(self.media)), 0
            )
            WatchlistService.get_watchlist_detail(self.watchlist.pk, self.owner)
            self.assertEqual(
                len(
                    WatchlistService.get_watchlist_items(self.watchlist.pk, self.owner)
                ),
                0,
            )
            WatchlistService.get_user_watchlist_status_for_media(self.owner, self.media)
            self.assertEqual(
                len(WatchlistService.search_user_watchlists(self.owner, "Public")), 1
            )
            self.assertEqual(
                len(
                    WatchlistService.search_in_watchlist(
                        self.watchlist.pk, self.owner, "One"
                    )
                ),
                0,
            )
            cached.assert_not_called()

    def test_follow_grant_and_revocation_are_immediately_visible(self):
        self.watchlist.visibility = "followers_only"
        self.watchlist.save(update_fields=["visibility"])
        WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)

        def visible():
            return (
                list(WatchlistService.get_user_watchlists(self.owner, self.viewer)),
                list(
                    WatchlistService.get_watchlists_containing(self.media, self.viewer)
                ),
            )

        self.assertEqual(visible(), ([], []))
        follow = Follow.objects.create(follower=self.viewer, following=self.owner)
        self.assertEqual(visible(), ([self.watchlist], [self.watchlist]))
        follow.delete()
        self.assertEqual(visible(), ([], []))

    def test_endpoint_specific_public_and_profile_privacy_is_preserved(self):
        self.owner.is_private = True
        self.owner.save(update_fields=["is_private"])
        Block.objects.create(blocker=self.owner, blocked=self.viewer)
        self.assertEqual(
            WatchlistService.get_watchlist_detail(self.watchlist.pk, self.viewer).pk,
            self.watchlist.pk,
        )
        with self.assertRaises(PermissionDenied):
            WatchlistService.get_user_public_watchlists(self.owner, self.viewer)
        self.watchlist.visibility = "followers_only"
        self.watchlist.save(update_fields=["visibility"])
        Follow.objects.create(follower=self.viewer, following=self.owner)
        with self.assertRaises(PermissionDenied):
            WatchlistService.get_watchlist_detail(self.watchlist.pk, self.viewer)

    def test_item_ordering_and_containing_limits_do_not_share_results(self):
        first = WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        second = WatchlistItem.objects.create(
            watchlist=self.watchlist, media=self.other_media, status="completed"
        )
        for ordering, expected in (
            ("added_at", [first, second]),
            ("-added_at", [second, first]),
        ):
            self.assertEqual(
                list(
                    WatchlistService.get_watchlist_items(
                        self.watchlist.pk, self.owner, ordering=ordering
                    )
                ),
                expected,
            )
        self.assertEqual(
            list(
                WatchlistService.get_watchlist_items(
                    self.watchlist.pk, self.owner, status="completed"
                )
            ),
            [second],
        )
        other = Watchlist.objects.create(
            user=self.owner, name="Second", visibility="public"
        )
        WatchlistItem.objects.create(watchlist=other, media=self.media)
        self.assertEqual(
            len(WatchlistService.get_watchlists_containing(self.media, limit=1)), 1
        )
        self.assertEqual(
            len(WatchlistService.get_watchlists_containing(self.media, limit=2)), 2
        )

    def test_detail_serialization_is_bounded_and_includes_total_count(self):
        for media in (self.media, self.other_media):
            WatchlistItem.objects.create(watchlist=self.watchlist, media=media)
        with self.assertNumQueries(3):
            data = WatchlistDetailSerializer(
                WatchlistService.get_watchlist_detail(self.watchlist.pk, self.owner)
            ).data
            self.assertEqual(data["item_count"], 2)
            self.assertEqual(len(data["items"]), 2)
        with self.assertNumQueries(3):
            data = WatchlistItemSerializer(
                WatchlistService.get_watchlist_items(self.watchlist.pk, self.owner),
                many=True,
            ).data
            self.assertEqual(len(data), 2)

    def test_live_media_and_owner_data_are_not_stale_snapshots(self):
        WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        WatchlistService.get_watchlist_detail(self.watchlist.pk, self.owner)
        self.media.title = "Updated title"
        self.media.save(update_fields=["title"])
        self.owner.username = "renamed-owner"
        self.owner.save(update_fields=["username"])
        data = WatchlistDetailSerializer(
            WatchlistService.get_watchlist_detail(self.watchlist.pk, self.owner)
        ).data
        self.assertEqual(data["owner_username"], "renamed-owner")
        self.assertEqual(data["items"][0]["media_title"], "Updated title")

    def test_default_creation_handles_reserved_names_without_audit_events(self):
        Watchlist.objects.owned_by(self.owner).update(is_default=False)
        Watchlist.objects.create(user=self.owner, name="My Watchlist 2")
        default = WatchlistService.get_default_watchlist(self.owner)
        self.assertEqual(default.name, "My Watchlist 3")
        self.assertTrue(default.is_default)
        self.assertEqual(WatchlistService.get_default_watchlist(self.owner), default)
        self.assertFalse(Activity.objects.filter(user=self.owner).exists())

    def test_scoped_membership_checks_each_list_not_only_the_latest_item(self):
        other = WatchlistService.get_default_watchlist(self.owner)
        for watchlist in (self.watchlist, other):
            WatchlistItem.objects.create(watchlist=watchlist, media=self.media)
        self.assertTrue(
            WatchlistService.is_media_in_user_watchlist(
                self.owner, self.media, self.watchlist.pk
            )
        )

    def test_unknown_integrity_failures_are_not_reported_as_duplicate_names(self):
        with patch.object(Watchlist, "save", side_effect=IntegrityError("unknown")):
            with self.assertRaisesRegex(IntegrityError, "unknown"):
                WatchlistService.create_watchlist(self.owner, "New")
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())
        with patch.object(Watchlist, "save", side_effect=IntegrityError("unknown")):
            with self.assertRaisesRegex(IntegrityError, "unknown"):
                WatchlistService.update_watchlist(
                    self.owner, self.watchlist.pk, name="Changed"
                )
        self.watchlist.refresh_from_db()
        self.assertEqual(self.watchlist.name, "Public collection")

    def test_named_duplicate_constraints_are_translated_after_savepoint_rollback(self):
        with self.assertRaises(IntegrityError) as captured:
            with transaction.atomic():
                Watchlist.objects.create(user=self.owner, name=self.watchlist.name)
        with patch.object(Watchlist, "save", side_effect=captured.exception):
            with self.assertRaisesRegex(ValidationError, "already have a watchlist"):
                WatchlistService.create_watchlist(self.owner, "New name")
        with patch.object(Watchlist, "save", side_effect=captured.exception):
            with self.assertRaisesRegex(ValidationError, "already have a watchlist"):
                WatchlistService.update_watchlist(
                    self.owner, self.watchlist.pk, name="New name"
                )
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())

    def test_move_translates_only_the_item_membership_constraint(self):
        WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        with self.assertRaises(IntegrityError) as captured:
            with transaction.atomic():
                WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        destination = WatchlistService.get_default_watchlist(self.owner)
        for error, expected in (
            (captured.exception, ValidationError),
            (IntegrityError("unrelated integrity error"), IntegrityError),
        ):
            with (
                self.subTest(error=error),
                patch.object(WatchlistItem, "save", side_effect=error),
                self.assertRaises(expected),
            ):
                WatchlistService.move_item_to_watchlist(
                    self.owner, self.media, self.watchlist.pk, destination.pk
                )
        self.assertTrue(
            WatchlistItem.objects.for_watchlist(self.watchlist)
            .for_media(self.media)
            .exists()
        )

    def test_activity_failures_rollback_the_entire_mutation(self):
        WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        destination = WatchlistService.get_default_watchlist(self.owner)
        operations = (
            lambda: WatchlistService.create_watchlist(self.owner, "Transient"),
            lambda: WatchlistService.update_watchlist(
                self.owner, self.watchlist.pk, name="Transient"
            ),
            lambda: WatchlistService.delete_watchlist(self.owner, self.watchlist.pk),
            lambda: WatchlistService.add_to_watchlist(
                self.owner, self.other_media, self.watchlist.pk
            ),
            lambda: WatchlistService.remove_from_watchlist(self.owner, self.media),
            lambda: WatchlistService.update_item_status(
                self.owner, self.media, "completed"
            ),
            lambda: WatchlistService.move_item_to_watchlist(
                self.owner, self.media, self.watchlist.pk, destination.pk
            ),
            lambda: WatchlistService.toggle_watchlist_item(self.owner, self.media),
        )
        before_lists = list(Watchlist.objects.order_by("pk").values())
        before_items = list(WatchlistItem.objects.order_by("pk").values())
        for operation in operations:
            with (
                self.subTest(operation=operation),
                patch(
                    "apps.watchlists.services.log",
                    side_effect=RuntimeError("audit failed"),
                ),
                self.assertRaisesRegex(RuntimeError, "audit failed"),
            ):
                operation()
            self.assertEqual(
                list(Watchlist.objects.order_by("pk").values()), before_lists
            )
            self.assertEqual(
                list(WatchlistItem.objects.order_by("pk").values()), before_items
            )


class WatchlistToggleRegressionTests(WatchlistFixtures, APITestCase):
    def test_post_uses_live_state_without_an_unlocked_state_preread(self):
        _auth(self.client, self.owner)
        url = reverse("watchlists:watchlist-toggle-item", args=[self.media.pk])
        cache.set(
            f"watchlist:v1:user:{self.owner.pk}:media:{self.media.pk}:button",
            {"in_watchlist": True},
        )
        with patch.object(
            WatchlistService,
            "get_user_watchlist_status_for_media",
            side_effect=AssertionError("unlocked state read"),
        ):
            self.assertEqual(
                self.client.post(url, {"status": "watching"}).status_code, 200
            )
            response = self.client.post(url, {"watchlist_id": "bad", "status": "bad"})
            self.assertEqual(response.data, {"in_watchlist": False})
        self.assertFalse(WatchlistItem.objects.for_user(self.owner).exists())


class WatchlistCacheTests(WatchlistFixtures, TransactionTestCase):
    def test_status_changes_invalidate_only_the_affected_statistics(self):
        item = WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        other = WatchlistService.get_default_watchlist(self.owner)
        keys = [
            namespace_key(CACHE_PREFIX, f"watchlist:{watchlist.pk}")
            for watchlist in (self.watchlist, other)
        ]
        discovery_key = namespace_key(CACHE_PREFIX, "discovery")
        tokens = [cache.get(key) for key in keys]
        discovery_token = cache.get(discovery_key)
        item.status = "completed"
        item.save(update_fields=["status", "updated_at"])
        self.assertNotEqual(cache.get(keys[0]), tokens[0])
        self.assertEqual(cache.get(keys[1]), tokens[1])
        self.assertEqual(cache.get(discovery_key), discovery_token)
        self.assertEqual(
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                "completed"
            ],
            1,
        )

    def test_late_discovery_reader_cannot_restore_an_old_ranking(self):
        def stale_fill(key, timeout, loader):
            value = loader()
            WatchlistService.create_watchlist(
                self.owner, "New public", visibility="public"
            )
            cache.set(key, value, timeout)
            return value

        with patch("core.cache.cached", side_effect=stale_fill):
            self.assertEqual(len(WatchlistService.get_public_watchlists()), 1)
        self.assertEqual(len(WatchlistService.get_public_watchlists()), 2)

    def test_stats_and_discovery_have_real_cache_hits_outside_transactions(self):
        with self.assertNumQueries(3):
            self.assertEqual(
                WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                    "total"
                ],
                0,
            )
        with self.assertNumQueries(2):
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)
        WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        for method in (
            WatchlistService.get_public_watchlists,
            WatchlistService.get_trending_watchlists,
        ):
            with self.subTest(method=method), self.assertNumQueries(2):
                self.assertEqual(method()[0].pk, self.watchlist.pk)
            with self.assertNumQueries(1):
                self.assertEqual(method()[0].pk, self.watchlist.pk)

    def test_invalidation_waits_for_commit_and_rollback_preserves_cached_data(self):
        WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)
        key = namespace_key(CACHE_PREFIX, f"watchlist:{self.watchlist.pk}")
        token = cache.get(key)
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with transaction.atomic():
                WatchlistService.add_to_watchlist(
                    self.owner, self.media, self.watchlist.pk
                )
                self.assertEqual(cache.get(key), token)
                self.assertEqual(
                    WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                        "total"
                    ],
                    1,
                )
                raise RuntimeError("rollback")
        self.assertEqual(cache.get(key), token)
        self.assertEqual(
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                "total"
            ],
            0,
        )
        self.assertFalse(Activity.objects.filter(user=self.owner).exists())
        with transaction.atomic():
            WatchlistService.add_to_watchlist(self.owner, self.media, self.watchlist.pk)
            self.assertEqual(cache.get(key), token)
        self.assertNotEqual(cache.get(key), token)
        self.assertEqual(
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                "total"
            ],
            1,
        )

    def test_cache_failure_does_not_prevent_writes_or_reads(self):
        with (
            patch("core.cache.cache.get", side_effect=ConnectionError),
            patch("core.cache.cache.set", side_effect=ConnectionError),
        ):
            WatchlistService.add_to_watchlist(self.owner, self.media, self.watchlist.pk)
            self.assertEqual(
                WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                    "total"
                ],
                1,
            )
            self.assertEqual(len(WatchlistService.get_trending_watchlists()), 1)
            self.assertEqual(len(WatchlistService.get_public_watchlists()), 1)

    def test_late_stats_reader_cannot_fill_the_new_namespace(self):
        def stale_fill(key, timeout, loader):
            value = loader()
            WatchlistService.add_to_watchlist(self.owner, self.media, self.watchlist.pk)
            cache.set(key, value, timeout)
            return value

        with patch("core.cache.cached", side_effect=stale_fill):
            self.assertEqual(
                WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                    "total"
                ],
                0,
            )
        self.assertEqual(
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                "total"
            ],
            1,
        )

    def test_cached_stats_do_not_authorize_private_reads(self):
        WatchlistService.get_watchlist_stats(self.watchlist.pk, self.viewer)
        self.watchlist.visibility = "private"
        with patch("core.cache.cache_set"):
            self.watchlist.save(update_fields=["visibility"])
        with self.assertRaises(PermissionDenied):
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.viewer)

    def test_discovery_caches_only_ids_and_hydrates_current_public_rows(self):
        WatchlistService.get_public_watchlists()
        key = namespaced_cache_key(
            CACHE_PREFIX, "discovery", {"kind": "public", "limit": 50}
        )
        self.assertEqual(cache.get(key), [self.watchlist.pk])
        self.owner.username = "current-username"
        self.owner.save(update_fields=["username"])
        self.assertEqual(
            WatchlistService.get_public_watchlists()[0].user.username,
            "current-username",
        )
        with patch("core.cache.cache_set"):
            self.watchlist.visibility = "private"
            self.watchlist.save(update_fields=["visibility"])
        self.assertEqual(WatchlistService.get_public_watchlists(), [])

    def test_public_limits_and_trending_windows_are_separate_variants(self):
        Watchlist.objects.bulk_create(
            [
                Watchlist(user=self.owner, name=f"Variant {n}", visibility="public")
                for n in range(24)
            ]
        )
        WatchlistService.invalidate()
        self.assertEqual(len(WatchlistService.get_public_watchlists(limit=20)), 20)
        self.assertEqual(len(WatchlistService.get_public_watchlists(limit=50)), 25)
        item = WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        WatchlistItem.objects.filter(pk=item.pk).update(
            added_at=timezone.now() - timedelta(days=14)
        )
        self.assertEqual(WatchlistService.get_trending_watchlists(days=7), [])
        self.assertEqual(
            [row.pk for row in WatchlistService.get_trending_watchlists(days=30)],
            [self.watchlist.pk],
        )
        self.assertEqual(
            WatchlistService.get_public_watchlists(exclude_user=self.owner), []
        )

    def test_arbitrary_discovery_variants_bypass_the_cache(self):
        with patch("apps.watchlists.services.cached_namespace") as cached:
            self.assertEqual(len(WatchlistService.get_public_watchlists(limit=3)), 1)
            WatchlistService.get_trending_watchlists(days=3, limit=50)
            WatchlistService.get_public_watchlists(exclude_user=self.viewer)
            cached.assert_not_called()

    def test_admin_item_save_move_and_delete_refresh_both_stats(self):
        destination = WatchlistService.get_default_watchlist(self.owner)
        for watchlist in (self.watchlist, destination):
            WatchlistService.get_watchlist_stats(watchlist.pk, self.owner)
        admin = WatchlistItemAdmin(WatchlistItem, AdminSite())
        item = WatchlistItem(
            watchlist=self.watchlist, media=self.media, status="watching"
        )
        admin.save_model(None, item, None, False)
        self.assertEqual(
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                "watching"
            ],
            1,
        )
        item.watchlist = destination
        admin.save_model(None, item, None, True)
        self.assertEqual(
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                "total"
            ],
            0,
        )
        self.assertEqual(
            WatchlistService.get_watchlist_stats(destination.pk, self.owner)["total"], 1
        )
        admin.delete_queryset(None, WatchlistItem.objects.filter(pk=item.pk))
        self.assertEqual(
            WatchlistService.get_watchlist_stats(destination.pk, self.owner)["total"], 0
        )

    def test_service_move_and_status_change_refresh_statistics(self):
        item, _ = WatchlistService.add_to_watchlist(
            self.owner, self.media, self.watchlist.pk
        )
        destination = WatchlistService.get_default_watchlist(self.owner)
        for watchlist in (self.watchlist, destination):
            WatchlistService.get_watchlist_stats(watchlist.pk, self.owner)
        WatchlistService.move_item_to_watchlist(
            self.owner, self.media, self.watchlist.pk, destination.pk
        )
        self.assertEqual(
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                "total"
            ],
            0,
        )
        WatchlistService.update_item_status(
            self.owner, self.media, "completed", destination.pk
        )
        self.assertEqual(
            WatchlistService.get_watchlist_stats(destination.pk, self.owner)[
                "completed"
            ],
            1,
        )
        self.assertTrue(WatchlistItem.objects.filter(pk=item.pk).exists())

    def test_admin_visibility_changes_and_deletion_refresh_discovery(self):
        WatchlistService.get_public_watchlists()
        admin = WatchlistAdmin(Watchlist, AdminSite())
        new = Watchlist(user=self.owner, name="Admin list", visibility="public")
        admin.save_model(None, new, None, False)
        self.assertEqual(len(WatchlistService.get_public_watchlists()), 2)
        new.visibility = "private"
        admin.save_model(None, new, None, True)
        self.assertEqual(len(WatchlistService.get_public_watchlists()), 1)
        admin.delete_queryset(None, Watchlist.objects.filter(pk=self.watchlist.pk))
        self.assertEqual(WatchlistService.get_public_watchlists(), [])

    def test_media_and_user_cascades_invalidate_without_dereferencing_deleted_rows(
        self,
    ):
        WatchlistItem.objects.create(watchlist=self.watchlist, media=self.media)
        WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)
        WatchlistService.get_trending_watchlists()
        self.media.delete()
        self.assertEqual(
            WatchlistService.get_watchlist_stats(self.watchlist.pk, self.owner)[
                "total"
            ],
            0,
        )
        self.assertEqual(WatchlistService.get_trending_watchlists(), [])
        WatchlistService.get_public_watchlists()
        self.owner.delete()
        self.assertEqual(WatchlistService.get_public_watchlists(), [])

    def test_bulk_demo_seeding_refreshes_warm_discovery(self):
        from apps.demo_data.services import cleanup_demo, seed_demo

        self.assertEqual(len(WatchlistService.get_public_watchlists()), 1)
        seed_demo("watchlist-cache", users=2)
        self.assertEqual(len(WatchlistService.get_public_watchlists()), 5)
        cleanup_demo("watchlist-cache")
        self.assertEqual(len(WatchlistService.get_public_watchlists()), 1)


class WatchlistConcurrencyTests(WatchlistFixtures, TransactionTestCase):
    def race(self, *operations):
        barrier = Barrier(len(operations))

        def run(operation):
            try:
                barrier.wait(timeout=10)
                return operation()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(operations)) as pool:
            futures = [pool.submit(run, operation) for operation in operations]
            return [future.result(timeout=20) for future in futures]

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_default_creation_returns_the_same_list(self):
        Watchlist.objects.owned_by(self.owner).update(is_default=False)
        ids = self.race(
            *[lambda: WatchlistService.get_default_watchlist(self.owner).pk] * 2
        )
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(
            Watchlist.objects.owned_by(self.owner).filter(is_default=True).count(), 1
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_default_switches_keep_exactly_one_default(self):
        other = WatchlistService.get_default_watchlist(self.owner)
        self.race(
            lambda: WatchlistService.set_default_watchlist(
                self.owner, self.watchlist.pk
            ),
            lambda: WatchlistService.set_default_watchlist(self.owner, other.pk),
        )
        self.assertEqual(
            Watchlist.objects.owned_by(self.owner).filter(is_default=True).count(), 1
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_toggles_are_two_serialized_transitions(self):
        results = self.race(
            *[lambda: WatchlistService.toggle_watchlist_item(self.owner, self.media)]
            * 2
        )
        self.assertCountEqual(
            [result["in_watchlist"] for result in results], [True, False]
        )
        self.assertFalse(WatchlistItem.objects.for_user(self.owner).exists())
        self.assertEqual(
            Activity.objects.filter(
                user=self.owner, event_type=EventType.WATCHLIST_ITEM_ADDED
            ).count(),
            1,
        )
        self.assertEqual(
            Activity.objects.filter(
                user=self.owner, event_type=EventType.WATCHLIST_ITEM_REMOVED
            ).count(),
            1,
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_duplicate_adds_create_one_item_and_one_event(self):
        created = self.race(
            *[
                lambda: WatchlistService.add_to_watchlist(
                    self.owner, self.media, self.watchlist.pk
                )[1]
            ]
            * 2
        )
        self.assertCountEqual(created, [True, False])
        self.assertEqual(WatchlistItem.objects.for_watchlist(self.watchlist).count(), 1)
        self.assertEqual(
            Activity.objects.filter(
                user=self.owner, event_type=EventType.WATCHLIST_ITEM_ADDED
            ).count(),
            1,
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_competing_moves_to_one_destination_preserve_the_losing_source(self):
        other = Watchlist.objects.create(user=self.owner, name="Other source")
        destination = WatchlistService.get_default_watchlist(self.owner)
        for watchlist in (self.watchlist, other):
            WatchlistItem.objects.create(watchlist=watchlist, media=self.media)

        def move(source):
            try:
                WatchlistService.move_item_to_watchlist(
                    self.owner, self.media, source.pk, destination.pk
                )
                return "moved"
            except ValidationError:
                return "duplicate"

        results = self.race(lambda: move(self.watchlist), lambda: move(other))
        self.assertCountEqual(results, ["moved", "duplicate"])
        self.assertEqual(WatchlistItem.objects.for_media(self.media).count(), 2)
        self.assertEqual(WatchlistItem.objects.for_watchlist(destination).count(), 1)
        self.assertEqual(
            Activity.objects.filter(
                user=self.owner, event_type=EventType.WATCHLIST_ITEM_MOVED
            ).count(),
            1,
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_queued_delete_rechecks_default_status_after_acquiring_owner_lock(self):
        locked, reached_lock, release = Event(), Event(), Event()

        def setter():
            try:
                with transaction.atomic():
                    WatchlistService.set_default_watchlist(
                        self.owner, self.watchlist.pk
                    )
                    locked.set()
                    if not release.wait(10):
                        raise AssertionError("Default switch timed out")
            finally:
                connections.close_all()

        def deleter():
            def capture(execute, sql, params, many, context):
                if "FOR UPDATE" in sql:
                    reached_lock.set()
                return execute(sql, params, many, context)

            try:
                with connection.execute_wrapper(capture):
                    with self.assertRaises(ValidationError):
                        WatchlistService.delete_watchlist(self.owner, self.watchlist.pk)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            setter_future = pool.submit(setter)
            try:
                self.assertTrue(locked.wait(10))
                delete_future = pool.submit(deleter)
                self.assertTrue(reached_lock.wait(10))
            finally:
                release.set()
            setter_future.result(timeout=20)
            delete_future.result(timeout=20)
        self.assertTrue(
            Watchlist.objects.filter(pk=self.watchlist.pk, is_default=True).exists()
        )
