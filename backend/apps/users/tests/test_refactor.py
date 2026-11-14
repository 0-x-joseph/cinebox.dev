import threading
from contextlib import redirect_stderr
from datetime import timedelta
from io import BytesIO, StringIO
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, connections, transaction
from django.test import (
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    skipUnlessDBFeature,
)
from django.urls import include, path, reverse
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from PIL import Image, features
from rest_framework.exceptions import NotAuthenticated, ValidationError
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.social.models import Block, Follow
from apps.social.services.follow import FollowService
from apps.users.avatar import AvatarService
from apps.users.models import User
from apps.users.serializers import AvatarUploadSerializer, UserUpdateSerializer
from apps.users.services import UserService, _public_profile_key
from apps.users.tests.test_avatar import FakeStorage, make_upload, png_bytes


class UserRefactorAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.viewer = User.objects.create_user(username="viewer")
        self.owner = User.objects.create_user(
            username="owner", email="owner@example.com", bio="Profile biography"
        )
        self.private = User.objects.create_user(username="private", is_private=True)

    def test_profile_access_matrix(self):
        for authenticated in (False, True):
            for username, anonymous_status in (
                ("owner", 200),
                ("private", 401),
                ("missing", 404),
            ):
                with self.subTest(authenticated=authenticated, username=username):
                    client = APIClient()
                    if authenticated:
                        client.force_authenticate(self.viewer)
                    response = client.get(reverse("get-user", args=[username]))
                    expected = (
                        200
                        if authenticated and username == "private"
                        else (anonymous_status)
                    )
                    self.assertEqual(response.status_code, expected, response.data)
                    self.assertIn("no-store", response["Cache-Control"])
                    self.assertIn("private", response["Cache-Control"])
                    if expected == 200:
                        self.assertEqual(response.data["username"], username)
                        self.assertEqual(
                            set(response.data),
                            {
                                "id",
                                "username",
                                "display_name",
                                "avatar",
                                "bio",
                                "followers_count",
                                "following_count",
                                "timezone",
                                "created_at",
                            },
                        )
                        self.assertEqual(response.json()["data"], response.data)

    def test_private_profile_cached_by_member_stays_inaccessible_to_anonymous(self):
        self.client.force_authenticate(self.viewer)
        url = reverse("get-user", args=[self.private.username])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_authenticate(None)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 401)
        self.assertIn("WWW-Authenticate", response)
        self.assertNotIn("bio", response.data)

    def test_privacy_changes_are_checked_before_cached_profiles(self):
        url = reverse("get-user", args=[self.owner.username])
        self.assertEqual(self.client.get(url).status_code, 200)
        User.objects.filter(pk=self.owner.pk).update(is_private=True)
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_authenticate(None)
        User.objects.filter(pk=self.owner.pk).update(is_private=False)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_cached_profile_does_not_survive_account_deletion(self):
        url = reverse("get-user", args=[self.owner.username])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.owner.delete()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_reused_username_does_not_return_previous_account(self):
        url = reverse("get-user", args=[self.owner.username])
        self.client.get(url)
        User.objects.filter(pk=self.owner.pk).update(username="renamed")
        replacement = User.objects.create_user(username="owner", bio="New account")
        response = self.client.get(url)
        self.assertEqual(response.data["id"], str(replacement.pk))
        self.assertEqual(response.data["bio"], "New account")

    def test_cookie_and_bearer_authentication_allow_private_profiles(self):
        token = str(AccessToken.for_user(self.viewer))
        for use_cookie in (False, True):
            with self.subTest(use_cookie=use_cookie):
                client = APIClient()
                if use_cookie:
                    client.cookies["access-token"] = token
                else:
                    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
                response = client.get(reverse("get-user", args=[self.private.username]))
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("email", response.data)

    def test_invalid_or_expired_credentials_are_not_treated_as_anonymous(self):
        expired = AccessToken.for_user(self.viewer)
        expired.set_exp(lifetime=timedelta(seconds=-1))
        for token in ("invalid", str(expired)):
            for use_cookie in (False, True):
                with self.subTest(token=token, use_cookie=use_cookie):
                    client = APIClient()
                    if use_cookie:
                        client.cookies["access-token"] = token
                    else:
                        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
                    self.assertEqual(
                        client.get(reverse("get-user", args=["owner"])).status_code, 401
                    )

    def test_profile_access_does_not_change_blocked_content_rules(self):
        Block.objects.create(blocker=self.owner, blocked=self.viewer)
        self.client.force_authenticate(self.viewer)
        response = self.client.get(reverse("get-user", args=["owner"]))
        self.assertEqual(response.status_code, 200)
        with self.assertRaisesMessage(
            PermissionDenied, "This profile is not available."
        ):
            UserService.enforce_profile_content_access(self.owner, self.viewer)

    def test_private_owner_can_read_their_own_profile(self):
        self.client.force_authenticate(self.private)
        response = self.client.get(reverse("get-user", args=["private"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(self.private.pk))

    def test_invalid_update_is_rejected_before_the_service(self):
        self.client.force_authenticate(self.owner)
        for data in (
            {"display_name": "x" * 51},
            {"username": "bad username"},
            {"username": "viewer"},
            {"is_private": "not-a-boolean"},
            {"language": "x" * 11},
            {"timezone": "x" * 51},
        ):
            with (
                self.subTest(data=data),
                patch.object(UserService, "update_profile") as update,
            ):
                response = self.client.patch(reverse("me"), data, format="json")
                self.assertEqual(response.status_code, 400)
                update.assert_not_called()

    def test_read_only_and_unknown_fields_remain_ignored(self):
        self.client.force_authenticate(self.owner)
        response = self.client.patch(
            reverse("me"),
            {
                "id": str(self.viewer.pk),
                "email": "changed@example.com",
                "avatar": "https://example.com/avatar.png",
                "avatar_key": "other/key",
                "followers_count": 50,
                "following_count": 50,
                "is_verified": True,
                "is_staff": True,
                "is_superuser": True,
                "password": "changed",
                "unknown": "ignored",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"message": "User updated successfully"})
        previous_password = self.owner.password
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.email, "owner@example.com")
        self.assertEqual(self.owner.avatar_key, "")
        self.assertIsNone(self.owner.avatar)
        self.assertEqual(self.owner.followers_count, 0)
        self.assertEqual(self.owner.following_count, 0)
        self.assertFalse(self.owner.is_staff)
        self.assertFalse(self.owner.is_superuser)
        self.assertEqual(self.owner.password, previous_password)

    def test_current_username_is_valid_and_partial_update_preserves_omitted_fields(
        self,
    ):
        self.client.force_authenticate(self.owner)
        response = self.client.patch(
            reverse("me"),
            {"username": "owner", "display_name": "New name"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.display_name, "New name")
        self.assertEqual(self.owner.bio, "Profile biography")

    def test_missing_avatar_file_is_rejected_before_the_service(self):
        self.client.force_authenticate(self.owner)
        with patch.object(AvatarService, "upload") as upload:
            response = self.client.post(reverse("me-avatar"), {}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(str(response.data["file"][0]), "No file was uploaded.")
        upload.assert_not_called()

    def test_cookie_mutations_still_require_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.cookies["access-token"] = str(AccessToken.for_user(self.owner))
        self.assertEqual(
            client.patch(reverse("me"), {}, format="json").status_code, 403
        )
        self.assertEqual(client.post(reverse("me-avatar"), {}).status_code, 403)
        self.assertEqual(client.delete(reverse("me-avatar")).status_code, 403)

    def test_unexpected_profile_failures_return_a_safe_logged_500(self):
        with (
            patch(
                "apps.users.services.get_object_or_404",
                side_effect=RuntimeError("internal-detail"),
            ),
            patch("core.exceptions.logger") as logger,
        ):
            response = self.client.get(reverse("get-user", args=["owner"]))
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("internal-detail", response.content.decode())
        self.assertIn("no-store", response["Cache-Control"])
        logger.exception.assert_called_once()

    def test_unexpected_update_failures_are_not_reported_as_username_errors(self):
        self.client.force_authenticate(self.owner)
        for error in (
            RuntimeError("internal-detail"),
            IntegrityError("other-constraint"),
        ):
            with (
                self.subTest(error=error),
                patch.object(User, "save", side_effect=error),
                patch("core.exceptions.logger") as logger,
            ):
                response = self.client.patch(
                    reverse("me"), {"bio": "Changed"}, format="json"
                )
                self.assertEqual(response.status_code, 500)
                self.assertNotIn(str(error), response.content.decode())
                logger.exception.assert_called_once()
                self.owner.refresh_from_db()
                self.assertEqual(self.owner.bio, "Profile biography")


class UserServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(username="owner", display_name="Old")
        self.other = User.objects.create_user(username="other")

    def test_update_from_stale_user_preserves_counters_and_avatar(self):
        User.objects.filter(pk=self.user.pk).update(
            followers_count=7, following_count=3, avatar_key="current/avatar.png"
        )
        result = UserService.update_profile(
            self.user, validated_data={"bio": "Updated"}
        )
        self.assertEqual(result.followers_count, 7)
        self.assertEqual(result.following_count, 3)
        self.assertEqual(result.avatar_key, "current/avatar.png")
        self.user.refresh_from_db()
        self.assertEqual(self.user.followers_count, 7)
        self.assertEqual(self.user.bio, "Updated")

    def test_empty_update_is_a_no_op(self):
        before = self.user.updated_at
        result = UserService.update_profile(self.user, validated_data={})
        self.assertEqual(result.updated_at, before)

    def test_database_username_conflict_after_validation_becomes_a_field_error(self):
        serializer = UserUpdateSerializer(
            self.user, data={"username": "contested"}, partial=True
        )
        serializer.is_valid(raise_exception=True)
        User.objects.create_user(username="contested")
        with self.assertRaises(ValidationError) as raised:
            UserService.update_profile(
                self.user, validated_data=serializer.validated_data
            )
        self.assertIn("username", raised.exception.detail)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "owner")

    def test_cache_invalidation_waits_for_commit(self):
        UserService.get_profile("owner")
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            UserService.update_profile(
                self.user, validated_data={"display_name": "New"}
            )
            self.assertEqual(UserService.get_profile("owner")["display_name"], "Old")
        self.assertTrue(callbacks)
        self.assertEqual(UserService.get_profile("owner")["display_name"], "New")

    def test_rollback_keeps_the_previous_profile_and_cache(self):
        UserService.get_profile("owner")
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            with self.assertRaises(RuntimeError), transaction.atomic():
                UserService.update_profile(
                    self.user, validated_data={"display_name": "New"}
                )
                raise RuntimeError("rollback")
        self.assertEqual(callbacks, [])
        self.user.refresh_from_db()
        self.assertEqual(self.user.display_name, "Old")
        self.assertEqual(UserService.get_profile("owner")["display_name"], "Old")

    def test_rename_invalidates_both_profile_keys(self):
        old_key = _public_profile_key("owner")
        new_key = _public_profile_key("renamed")
        UserService.get_profile("owner")
        cache.set(new_key, {"id": "stale"})
        with self.captureOnCommitCallbacks(execute=True):
            UserService.update_profile(
                self.user, validated_data={"username": "renamed"}
            )
        self.assertIsNone(cache.get(old_key))
        self.assertIsNone(cache.get(new_key))
        self.assertEqual(UserService.get_profile("renamed")["id"], str(self.user.pk))

    def test_profile_updates_refresh_embedded_follower_and_following_profiles(self):
        Follow.objects.create(follower=self.other, following=self.user)
        Follow.objects.create(follower=self.user, following=self.other)
        self.assertEqual(
            FollowService.get_following_list(self.other)[0]["following"][
                "display_name"
            ],
            "Old",
        )
        self.assertEqual(
            FollowService.get_followers_list(self.other)[0]["follower"]["display_name"],
            "Old",
        )
        with self.captureOnCommitCallbacks(execute=True):
            UserService.update_profile(
                self.user, validated_data={"display_name": "New", "username": "renamed"}
            )
        for profile in (
            FollowService.get_following_list(self.other)[0]["following"],
            FollowService.get_followers_list(self.other)[0]["follower"],
        ):
            self.assertEqual(profile["display_name"], "New")
            self.assertEqual(profile["username"], "renamed")

    def test_cache_failure_does_not_skip_private_profile_access_checks(self):
        User.objects.filter(pk=self.user.pk).update(is_private=True)
        with patch("core.cache.cache") as unavailable:
            unavailable.get.side_effect = RuntimeError("cache unavailable")
            with self.assertRaises(NotAuthenticated):
                UserService.get_profile("owner")
            unavailable.get.assert_not_called()


class AvatarServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(username="owner")
        self.storage = FakeStorage()
        self.enterContext(
            patch("apps.users.avatar.get_avatars_storage", return_value=self.storage)
        )
        self.enterContext(
            patch(
                "apps.users.serializers.get_avatars_storage", return_value=self.storage
            )
        )

    def upload(self):
        with self.captureOnCommitCallbacks(execute=True):
            return AvatarService.upload(
                self.user, make_upload("avatar.png", png_bytes())
            )

    def test_storage_returned_key_and_model_key_length_are_used(self):
        save = self.storage.save

        def renamed(name, content, max_length=None):
            return save(name.replace(".png", "_stored.png"), content, max_length)

        with patch.object(self.storage, "save", side_effect=renamed) as save_mock:
            current = self.upload()
        self.assertTrue(current.avatar_key.endswith("_stored.png"))
        self.assertIn(current.avatar_key, self.storage.objects)
        self.assertEqual(save_mock.call_args.kwargs["max_length"], 255)

    def test_stale_user_replacements_remove_the_actual_previous_object(self):
        first = self.upload()
        second = self.upload()
        self.assertNotEqual(first.avatar_key, second.avatar_key)
        self.assertEqual(set(self.storage.objects), {second.avatar_key})
        self.assertEqual(self.storage.deleted, [first.avatar_key])

    def test_legacy_full_uuid_paths_can_be_replaced_and_removed(self):
        for remove in (False, True):
            with self.subTest(remove=remove):
                key = f"{self.user.pk}/legacy.png"
                self.storage.objects[key] = png_bytes()
                User.objects.filter(pk=self.user.pk).update(avatar_key=key)
                with self.captureOnCommitCallbacks(execute=True):
                    if remove:
                        current = AvatarService.remove(self.user)
                    else:
                        current = AvatarService.upload(
                            self.user, make_upload("avatar.png", png_bytes())
                        )
                self.assertNotIn(key, self.storage.objects)
                self.assertNotEqual(current.avatar_key, key)

    def test_previous_object_cleanup_waits_for_commit(self):
        previous = self.upload().avatar_key
        with self.captureOnCommitCallbacks(execute=True):
            current = AvatarService.upload(
                self.user, make_upload("next.png", png_bytes())
            )
            self.assertIn(previous, self.storage.objects)
        self.assertNotIn(previous, self.storage.objects)
        self.assertIn(current.avatar_key, self.storage.objects)

    def test_remove_clears_database_reference_before_object_cleanup(self):
        previous = self.upload().avatar_key
        delete = self.storage.delete

        def check_reference(key):
            self.assertEqual(User.objects.get(pk=self.user.pk).avatar_key, "")
            delete(key)

        with patch.object(self.storage, "delete", side_effect=check_reference):
            with self.captureOnCommitCallbacks(execute=True):
                AvatarService.remove(self.user)
                self.assertIn(previous, self.storage.objects)
        self.assertNotIn(previous, self.storage.objects)

    def test_failed_database_assignment_removes_new_object_and_keeps_previous(self):
        previous = self.upload().avatar_key
        with patch.object(User, "save", side_effect=RuntimeError("database failure")):
            with self.assertRaisesMessage(RuntimeError, "database failure"):
                self.upload()
        self.assertEqual(set(self.storage.objects), {previous})
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_key, previous)

    def test_failed_storage_upload_keeps_previous_reference_and_object(self):
        previous = self.upload().avatar_key
        with patch.object(
            self.storage, "save", side_effect=RuntimeError("storage failure")
        ):
            with self.assertRaisesMessage(RuntimeError, "storage failure"):
                self.upload()
        self.assertEqual(set(self.storage.objects), {previous})
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_key, previous)

    def test_failed_old_object_cleanup_is_logged_without_failing_the_update(self):
        previous = self.upload().avatar_key
        with (
            patch.object(
                self.storage, "delete", side_effect=RuntimeError("storage failure")
            ),
            patch("apps.users.avatar.logger") as logger,
        ):
            current = self.upload()
        logger.warning.assert_called_once()
        self.assertNotEqual(current.avatar_key, previous)
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_key, current.avatar_key)

    def test_failed_remove_cleanup_is_logged_and_reference_stays_cleared(self):
        self.upload()
        with (
            patch.object(
                self.storage, "delete", side_effect=RuntimeError("storage failure")
            ),
            patch("apps.users.avatar.logger") as logger,
            self.captureOnCommitCallbacks(execute=True),
        ):
            AvatarService.remove(self.user)
        logger.warning.assert_called_once()
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_key, "")

    def test_failed_compensation_does_not_hide_the_original_error(self):
        with (
            patch.object(User, "save", side_effect=RuntimeError("database failure")),
            patch.object(
                self.storage, "delete", side_effect=RuntimeError("storage failure")
            ),
            patch("apps.users.avatar.logger") as logger,
        ):
            with self.assertRaisesMessage(RuntimeError, "database failure"):
                self.upload()
        logger.warning.assert_called_once()

    def test_dimensions_are_checked_before_loading_image_pixels(self):
        image = Mock(width=4097, height=4096)
        with patch("apps.users.avatar.Image.open") as open_image:
            open_image.return_value.__enter__.return_value = image
            with self.assertRaises(ValidationError):
                self.upload()
        image.load.assert_not_called()
        self.assertEqual(self.storage.objects, {})

    def test_decompression_bombs_are_validation_errors(self):
        with patch(
            "apps.users.avatar.Image.open", side_effect=Image.DecompressionBombError
        ):
            with self.assertRaises(ValidationError):
                self.upload()
        self.assertEqual(self.storage.objects, {})

    def test_supported_formats_are_reencoded_without_metadata(self):
        formats = ["JPEG", "PNG"]
        if features.check("webp"):
            formats.append("WEBP")
        for image_format in formats:
            with self.subTest(image_format=image_format):
                source = BytesIO()
                image = Image.new("RGB", (16, 16), "red")
                exif = image.getexif()
                exif[0x010F] = "Private camera metadata"
                image.save(source, format=image_format, exif=exif.tobytes())
                with self.captureOnCommitCallbacks(execute=True):
                    current = AvatarService.upload(
                        self.user, make_upload("avatar.bin", source.getvalue())
                    )
                stored = self.storage.objects[current.avatar_key]
                with Image.open(BytesIO(stored)) as result:
                    self.assertEqual(result.format, image_format)
                    self.assertEqual(dict(result.getexif()), {})
                self.assertNotIn(b"Private camera metadata", stored)

    def test_avatar_updates_refresh_profiles_embedded_in_follow_lists(self):
        follower = User.objects.create_user(username="follower")
        Follow.objects.create(follower=follower, following=self.user)
        self.assertIsNone(
            FollowService.get_following_list(follower)[0]["following"]["avatar"]
        )
        current = self.upload()
        self.assertEqual(
            FollowService.get_following_list(follower)[0]["following"]["avatar"],
            self.storage.url(current.avatar_key),
        )
        with self.captureOnCommitCallbacks(execute=True):
            AvatarService.remove(self.user)
        self.assertIsNone(
            FollowService.get_following_list(follower)[0]["following"]["avatar"]
        )


class UserSchemaTests(SimpleTestCase):
    def test_user_contracts_match_requests_access_rules_and_enveloped_responses(self):
        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator(
                patterns=[path("api/v1/users/", include("apps.users.urls"))]
            ).get_schema(request=None, public=True)
        self.assertEqual(diagnostics.getvalue(), "")
        validate_schema(schema)
        self.assertEqual(len(schema["paths"]), 3)
        profile = schema["paths"]["/api/v1/users/{username}/"]["get"]
        self.assertIn({}, profile["security"])
        self.assertTrue(any(security for security in profile["security"]))
        self.assertEqual(set(profile["responses"]), {"200", "401", "404", "500"})
        patch_profile = schema["paths"]["/api/v1/users/me/"]["patch"]
        self.assertNotIn({}, patch_profile["security"])
        components = schema["components"]["schemas"]
        update = components["PatchedUserUpdate"]
        self.assertEqual(
            set(update["properties"]),
            {
                "username",
                "display_name",
                "first_name",
                "last_name",
                "bio",
                "is_private",
                "language",
                "timezone",
            },
        )
        self.assertNotIn("required", update)
        avatar = schema["paths"]["/api/v1/users/me/avatar/"]["post"]
        self.assertEqual(set(avatar["requestBody"]["content"]), {"multipart/form-data"})
        upload = components["AvatarUpload"]
        self.assertEqual(upload["required"], ["file"])
        self.assertEqual(upload["properties"]["file"]["format"], "binary")
        self.assertTrue(AvatarUploadSerializer().fields["file"].required)
        for response_name, data_name in (
            ("UserPublicResponse", "UserPublic"),
            ("UserMeResponse", "UserMe"),
            ("UserUpdateEnvelope", "UserUpdateResponse"),
        ):
            response = components[response_name]["properties"]
            self.assertEqual(
                set(response),
                {"success", "status_code", "message", "data", "errors", "meta"},
            )
            self.assertEqual(
                response["data"], {"$ref": f"#/components/schemas/{data_name}"}
            )


class UserConcurrencyTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(username="owner")
        self.other = User.objects.create_user(username="other")
        self.storage = FakeStorage()
        self.enterContext(
            patch("apps.users.avatar.get_avatars_storage", return_value=self.storage)
        )

    def run_concurrently(self, operations):
        barrier = threading.Barrier(len(operations))
        results, errors = [], []

        def worker(operation):
            try:
                barrier.wait(timeout=10)
                results.append(operation())
            except Exception as exc:
                errors.append(exc)
            finally:
                connections.close_all()

        threads = [
            threading.Thread(target=worker, args=[operation])
            for operation in operations
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        return results

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_partial_updates_preserve_both_changes(self):
        self.run_concurrently(
            [
                lambda: UserService.update_profile(
                    self.user, validated_data={"bio": "New bio"}
                ),
                lambda: UserService.update_profile(
                    self.user, validated_data={"display_name": "New name"}
                ),
            ]
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.bio, "New bio")
        self.assertEqual(self.user.display_name, "New name")

    @skipUnlessDBFeature("has_select_for_update")
    def test_profile_update_and_follow_preserve_counter_changes(self):
        self.run_concurrently(
            [
                lambda: UserService.update_profile(
                    self.user, validated_data={"bio": "New bio"}
                ),
                lambda: FollowService.follow_user(self.other, self.user),
            ]
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.bio, "New bio")
        self.assertEqual(self.user.followers_count, 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_competing_validated_username_updates_return_one_field_error(self):
        def update(user):
            try:
                UserService.update_profile(
                    user, validated_data={"username": "contested"}
                )
            except ValidationError as exc:
                self.assertIn("username", exc.detail)
                return "conflict"
            return "updated"

        results = self.run_concurrently(
            [lambda: update(self.user), lambda: update(self.other)]
        )
        self.assertCountEqual(results, ["updated", "conflict"])
        self.assertEqual(User.objects.filter(username="contested").count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_avatar_uploads_keep_only_the_current_object(self):
        previous = AvatarService.upload(self.user, make_upload("old.png", png_bytes()))
        results = self.run_concurrently(
            [
                lambda: AvatarService.upload(
                    self.user, make_upload("first.png", png_bytes())
                ),
                lambda: AvatarService.upload(
                    self.user, make_upload("second.png", png_bytes())
                ),
            ]
        )
        self.user.refresh_from_db()
        self.assertEqual(set(self.storage.objects), {self.user.avatar_key})
        self.assertIn(previous.avatar_key, self.storage.deleted)
        self.assertIn(self.user.avatar_key, [result.avatar_key for result in results])
        self.assertNotIn(self.user.avatar_key, self.storage.deleted)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_avatar_upload_and_remove_leave_consistent_storage(self):
        AvatarService.upload(self.user, make_upload("old.png", png_bytes()))
        self.run_concurrently(
            [
                lambda: AvatarService.upload(
                    self.user, make_upload("new.png", png_bytes())
                ),
                lambda: AvatarService.remove(self.user),
            ]
        )
        self.user.refresh_from_db()
        expected = {self.user.avatar_key} if self.user.avatar_key else set()
        self.assertEqual(set(self.storage.objects), expected)
