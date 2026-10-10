import copy

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from unittest.mock import patch

from apps.watchlists.models import Watchlist, WatchlistItem
from apps.watchlists.serializers import WatchlistSerializer, WatchlistItemSerializer
from apps.watchlists import services
from apps.watchlists.permissions import IsWatchlistOwner
from apps.media.models import Media
from apps.media.tests import (
    movie_payload,
    movie_search_item,
    search_response,
    tv_payload,
)
from apps.users.models import User
from rest_framework_simplejwt.tokens import AccessToken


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
        wl = services.create_watchlist(
            user=self.user, name="My List", description="desc", visibility="public"
        )
        self.assertEqual(wl.name, "My List")
        self.assertEqual(wl.visibility, "public")
        self.assertTrue(Watchlist.objects.filter(id=wl.id).exists())

    def test_create_watchlist_duplicate_name(self):
        services.create_watchlist(user=self.user, name="Same Name")
        with self.assertRaises(Exception):
            services.create_watchlist(user=self.user, name="Same Name")

    def test_create_watchlist_invalid_visibility(self):
        with self.assertRaises(Exception) as cm:
            services.create_watchlist(user=self.user, name="Bad", visibility="invalid")
        self.assertIn("Invalid visibility", str(cm.exception))

    def test_update_watchlist(self):
        wl = services.create_watchlist(user=self.user, name="Original")
        updated = services.update_watchlist(
            user=self.user, watchlist_id=wl.id, name="Updated"
        )
        self.assertEqual(updated.name, "Updated")

    def test_update_watchlist_not_owner(self):
        other = User.objects.create_user(username="other", password="pass")
        wl = services.create_watchlist(user=self.user, name="Test")
        with self.assertRaises(Exception):
            services.update_watchlist(user=other, watchlist_id=wl.id, name="Hacked")

    def test_delete_watchlist(self):
        wl = services.create_watchlist(user=self.user, name="To Delete")
        result = services.delete_watchlist(user=self.user, watchlist_id=wl.id)
        self.assertTrue(result)
        self.assertFalse(Watchlist.objects.filter(id=wl.id).exists())

    def test_delete_default_watchlist_fails(self):
        wl = services.create_watchlist(
            user=self.user, name="Default", visibility="private"
        )
        services.set_default_watchlist(user=self.user, watchlist_id=wl.id)
        with self.assertRaises(Exception):
            services.delete_watchlist(user=self.user, watchlist_id=wl.id)

    def test_set_default_watchlist(self):
        wl1 = services.create_watchlist(user=self.user, name="First")
        wl2 = services.create_watchlist(user=self.user, name="Second")
        services.set_default_watchlist(user=self.user, watchlist_id=wl2.id)
        wl1.refresh_from_db()
        wl2.refresh_from_db()
        self.assertFalse(wl1.is_default)
        self.assertTrue(wl2.is_default)

    def test_add_to_watchlist(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        item, created = services.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id, status="watching"
        )
        self.assertTrue(created)
        self.assertEqual(item.status, "watching")
        self.assertTrue(WatchlistItem.objects.filter(id=item.id).exists())

    def test_add_to_watchlist_invalid_status(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        with self.assertRaises(Exception) as cm:
            services.add_to_watchlist(
                user=self.user, media=self.media, watchlist_id=wl.id, status="invalid"
            )
        self.assertIn("Invalid status", str(cm.exception))

    def test_add_to_watchlist_duplicate(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl.id)
        item, created = services.add_to_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        self.assertFalse(created)
        self.assertEqual(
            WatchlistItem.objects.filter(watchlist=wl, media=self.media).count(), 1
        )

    def test_remove_from_watchlist(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl.id)
        removed = services.remove_from_watchlist(
            user=self.user, media=self.media, watchlist_id=wl.id
        )
        self.assertTrue(removed)

    def test_update_item_status(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl.id)
        item = services.update_item_status(
            user=self.user, media=self.media, status="completed", watchlist_id=wl.id
        )
        self.assertEqual(item.status, "completed")

    def test_update_item_status_invalid(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl.id)
        with self.assertRaises(Exception) as cm:
            services.update_item_status(
                user=self.user, media=self.media, status="invalid", watchlist_id=wl.id
            )
        self.assertIn("Invalid status", str(cm.exception))

    def test_move_item(self):
        wl1 = services.create_watchlist(user=self.user, name="Source")
        wl2 = services.create_watchlist(user=self.user, name="Dest")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl1.id)
        item = services.move_item_to_watchlist(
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
        services.create_watchlist(user=self.user, name="List 1")
        services.create_watchlist(user=self.user, name="List 2")
        watchlists = services.get_user_watchlists(self.user)
        self.assertEqual(len(watchlists), 3)
        names = {w.name for w in watchlists}
        self.assertIn("List 1", names)
        self.assertIn("List 2", names)

    def test_get_watchlist_detail_public(self):
        wl = services.create_watchlist(
            user=self.user, name="Public", visibility="public"
        )
        other = User.objects.create_user(username="other", password="pass")
        detail = services.get_watchlist_detail(wl.id, viewer=other)
        self.assertEqual(detail.id, wl.id)

    def test_get_watchlist_detail_private_no_access(self):
        wl = services.create_watchlist(
            user=self.user, name="Private", visibility="private"
        )
        other = User.objects.create_user(username="other", password="pass")
        with self.assertRaises(Exception):
            services.get_watchlist_detail(wl.id, viewer=other)

    def test_get_watchlist_detail_followers_only(self):
        from apps.social.models import Follow

        wl = services.create_watchlist(
            user=self.user, name="Followers", visibility="followers_only"
        )
        other = User.objects.create_user(username="other", password="pass")
        Follow.objects.create(follower=other, following=self.user)
        detail = services.get_watchlist_detail(wl.id, viewer=other)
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
        services.create_watchlist(user=self.user, name="List 1")
        services.create_watchlist(user=self.user, name="List 2")
        response = self.client.get(
            reverse("watchlists:user-watchlists", args=["testuser"])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # testuser has default (signal) + 2 created = 3; paginated
        self.assertEqual(len(response.data["results"]), 3)

    def test_get_my_watchlists(self):
        services.create_watchlist(user=self.user, name="My List")
        response = self.client.get(reverse("watchlists:my-watchlists"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_watchlist_detail_get(self):
        wl = services.create_watchlist(user=self.user, name="Detail Test")
        response = self.client.get(reverse("watchlists:watchlist-detail", args=[wl.id]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("id", response.data)
        self.assertIn("items", response.data)

    def test_watchlist_detail_private_no_access(self):
        wl = services.create_watchlist(
            user=self.user, name="Private", visibility="private"
        )
        _auth(self.client, self.other)
        response = self.client.get(reverse("watchlists:watchlist-detail", args=[wl.id]))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_watchlist_detail_public_access(self):
        wl = services.create_watchlist(
            user=self.user, name="Public", visibility="public"
        )
        _auth(self.client, self.other)
        response = self.client.get(reverse("watchlists:watchlist-detail", args=[wl.id]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_watchlist_patch(self):
        wl = services.create_watchlist(user=self.user, name="Original")
        response = self.client.patch(
            reverse("watchlists:watchlist-detail", args=[wl.id]),
            {"name": "Updated"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Updated")

    def test_watchlist_patch_other_user(self):
        wl = services.create_watchlist(user=self.user, name="Mine")
        _auth(self.client, self.other)
        response = self.client.patch(
            reverse("watchlists:watchlist-detail", args=[wl.id]),
            {"name": "Hacked"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_watchlist_delete(self):
        wl = services.create_watchlist(user=self.user, name="To Delete")
        response = self.client.delete(
            reverse("watchlists:watchlist-detail", args=[wl.id])
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_watchlist_delete_default_fails(self):
        wl = services.create_watchlist(user=self.user, name="Default")
        services.set_default_watchlist(user=self.user, watchlist_id=wl.id)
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
        wl1 = services.create_watchlist(user=self.user, name="First")
        wl2 = services.create_watchlist(user=self.user, name="Second")
        services.set_default_watchlist(user=self.user, watchlist_id=wl1.id)
        response = self.client.post(
            reverse("watchlists:watchlist-set-default", args=[wl2.id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["is_default"], True)

    def test_set_default_watchlist_other_user(self):
        wl = services.create_watchlist(user=self.user, name="Mine")
        _auth(self.client, self.other)
        response = self.client.post(
            reverse("watchlists:watchlist-set-default", args=[wl.id])
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_add_item(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        response = self.client.post(
            reverse("watchlists:watchlist-add-item", args=[wl.id]),
            {"media_id": self.media.id, "status": "watching"},
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("item", response.data)
        self.assertEqual(response.data["created"], True)

    def test_add_item_no_media_id(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        response = self.client.post(
            reverse("watchlists:watchlist-add-item", args=[wl.id]),
            {},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_add_item_invalid_status(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        response = self.client.post(
            reverse("watchlists:watchlist-add-item", args=[wl.id]),
            {"media_id": self.media.id, "status": "invalid"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_add_item_to_other_user_watchlist(self):
        wl = services.create_watchlist(user=self.other, name="Their List")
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
        wl = services.create_watchlist(user=self.user, name="Test")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl.id)
        response = self.client.delete(
            reverse("watchlists:watchlist-remove-item", args=[wl.id, self.media.id])
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_remove_item_from_other_watchlist(self):
        wl = services.create_watchlist(user=self.other, name="Their List")
        services.add_to_watchlist(user=self.other, media=self.media, watchlist_id=wl.id)
        response = self.client.delete(
            reverse("watchlists:watchlist-remove-item", args=[wl.id, self.media.id])
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_remove_item_not_found(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        other_media = Media.objects.create(
            tmdb_id=999, media_type=Media.MediaTypeChoices.MOVIE, title="Other"
        )
        response = self.client.delete(
            reverse("watchlists:watchlist-remove-item", args=[wl.id, other_media.id])
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_update_item_status(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl.id)
        response = self.client.patch(
            reverse("watchlists:watchlist-update-status", args=[wl.id, self.media.id]),
            {"status": "completed"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "completed")

    def test_update_item_status_invalid(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl.id)
        response = self.client.patch(
            reverse("watchlists:watchlist-update-status", args=[wl.id, self.media.id]),
            {"status": "invalid"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_item_status_other_user(self):
        wl = services.create_watchlist(user=self.other, name="Their List")
        services.add_to_watchlist(user=self.other, media=self.media, watchlist_id=wl.id)
        response = self.client.patch(
            reverse("watchlists:watchlist-update-status", args=[wl.id, self.media.id]),
            {"status": "completed"},
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_move_item(self):
        wl1 = services.create_watchlist(user=self.user, name="Source")
        wl2 = services.create_watchlist(user=self.user, name="Dest")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl1.id)
        response = self.client.post(
            reverse("watchlists:watchlist-move-item", args=[self.media.id]),
            {"from_watchlist_id": wl1.id, "to_watchlist_id": wl2.id},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "plan_to_watch")

    def test_move_item_to_other_user_watchlist(self):
        wl1 = services.create_watchlist(user=self.user, name="Source")
        wl2 = services.create_watchlist(user=self.other, name="Dest")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl1.id)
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
        wl = services.create_watchlist(user=self.user, name="Test")
        response = self.client.post(
            reverse("watchlists:watchlist-toggle-item", args=[self.media.id]),
            {"watchlist_id": wl.id, "status": "watching"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["in_watchlist"], True)

    def test_toggle_watchlist_item_toggle_off(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl.id)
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
        services.create_watchlist(user=self.user, name="Cool Movies")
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
        wl = services.create_watchlist(user=self.user, name="Test")
        services.add_to_watchlist(user=self.user, media=self.media, watchlist_id=wl.id)
        response = self.client.get(
            reverse("watchlists:watchlist-search-in-watchlist", args=[wl.id]),
            {"q": "Fight"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)

    def test_search_in_watchlist_no_query(self):
        wl = services.create_watchlist(user=self.user, name="Test")
        response = self.client.get(
            reverse("watchlists:watchlist-search-in-watchlist", args=[wl.id])
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_search_in_watchlist_no_access(self):
        wl = services.create_watchlist(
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
