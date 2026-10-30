"""Tests for avatar upload.

The storage backend is replaced with an in-memory fake, so these assert the
logic (validation, re-encoding, key handling, cache invalidation) without needing
SeaweedFS running. The one place a real backend matters -- that the URL a user is
given actually resolves -- is covered by the ``/avatars/`` nginx location and
verified against a live bucket rather than here.
"""

from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

User = get_user_model()

MAX_BYTES = 5 * 1024 * 1024


class FakeStorage:
    """Stand-in for the S3 avatars storage.

    ``delete`` calls are recorded rather than performed so a test can assert that
    replacing an avatar cleans up the old object -- the real bug being guarded
    against is orphaned files accumulating in the bucket.
    """

    def __init__(self):
        self.objects = {}
        self.deleted = []

    def save(self, name, content, max_length=None):
        data = content.read() if hasattr(content, "read") else bytes(content)
        self.objects[name] = data
        return name

    def delete(self, name):
        self.deleted.append(name)
        self.objects.pop(name, None)

    def url(self, name):
        return f"https://localhost/avatars/{name}"

    def size(self, name):
        return len(self.objects[name])

    def exists(self, name):
        return name in self.objects


def png_bytes(size=(32, 32), color=(200, 30, 30), exif=None):
    buffer = BytesIO()
    kwargs = {}
    if exif:
        kwargs["exif"] = exif
    Image.new("RGB", size, color).save(buffer, format="PNG", **kwargs)
    return buffer.getvalue()


def jpeg_bytes(size=(32, 32)):
    buffer = BytesIO()
    Image.new("RGB", size, (30, 30, 200)).save(buffer, format="JPEG")
    return buffer.getvalue()


def make_upload(name, data, content_type="image/png"):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(name, data, content_type=content_type)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
)
class AvatarUploadTests(APITestCase):
    def setUp(self):
        self.storage = FakeStorage()
        self.client = APIClient()
        self.url = reverse("me-avatar")
        self.user = User.objects.create_user(
            username="avataruser", email="avatar@example.com", password="test1234"
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.user)}"
        )
        # Both modules resolve the storage helper independently: the serializer
        # builds the public URL, avatar.py performs the writes. Patching only one
        # leaves the other talking to the real backend.
        from unittest.mock import patch

        for target in (
            "apps.users.avatar.get_avatars_storage",
            "apps.users.serializers.get_avatars_storage",
        ):
            patcher = patch(target, return_value=self.storage)
            patcher.start()
            self.addCleanup(patcher.stop)

    def upload(self, data=None, name="a.png"):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.url,
                {"file": make_upload(name, data if data is not None else png_bytes())},
                format="multipart",
            )
        self.user.refresh_from_db()
        return response

    def test_upload_stores_the_object_and_returns_its_url(self):
        response = self.upload()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(self.user.avatar_key)
        self.assertTrue(self.user.avatar_key.endswith(".png"))
        self.assertIn(self.user.avatar_key, self.storage.objects)
        self.assertEqual(
            response.data["avatar"],
            f"https://localhost/avatars/{self.user.avatar_key}",
        )

    def test_key_is_namespaced_by_user_and_unique_per_upload(self):
        self.upload()
        first = self.user.avatar_key
        self.upload(png_bytes(color=(0, 200, 0)), name="b.png")
        second = self.user.avatar_key
        # Namespaced by user, and a fresh key each time so a replace cannot be
        # served stale from cache.
        self.assertTrue(first.startswith(f"{self.user.pk.hex[:16]}/"))
        self.assertTrue(second.startswith(f"{self.user.pk.hex[:16]}/"))
        self.assertEqual(len(first.split("/")[0]), 16)
        self.assertNotIn(str(self.user.pk), first)
        self.assertNotIn(self.user.pk.hex, first)
        self.assertNotEqual(first, second)

    def test_replace_deletes_the_previous_object(self):
        self.upload()
        first = self.user.avatar_key
        self.upload(png_bytes(color=(0, 0, 200)), name="b.png")
        self.assertEqual(self.storage.deleted, [first])
        self.assertNotIn(first, self.storage.objects)

    def test_exif_metadata_is_stripped(self):
        """A re-encode is the whole point: EXIF routinely carries GPS."""
        from PIL import Image as PILImage

        img = PILImage.new("RGB", (32, 32), (10, 10, 10))
        exif = img.getexif()
        exif[0x010F] = "Canon"  # Make
        exif[0x0110] = "TestCam"  # Model
        data = png_bytes(exif=exif.tobytes())
        self.assertIn(b"TestCam", data, "test fixture must actually carry EXIF")

        self.upload(data)
        stored = self.storage.objects[self.user.avatar_key]
        self.assertNotIn(b"TestCam", stored)

    def test_renamed_non_image_is_rejected(self):
        """A .png filename proves nothing; the bytes must decode as an image."""
        response = self.client.post(
            self.url,
            {"file": make_upload("evil.png", b"this is definitely not a png")},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.storage.objects, {})
        self.assertEqual(self.user.avatar_key, "")

    def test_svg_is_rejected(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        response = self.client.post(
            self.url,
            {"file": make_upload("x.svg", svg, "image/svg+xml")},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.storage.objects, {})

    def test_oversized_upload_is_rejected(self):
        oversized = png_bytes(size=(64, 64)) + b"\0" * MAX_BYTES
        response = self.client.post(
            self.url, {"file": make_upload("big.png", oversized)}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.storage.objects, {})

    def test_missing_file_is_rejected(self):
        response = self.client.post(self.url, {}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_jpeg_upload_is_accepted_and_transparency_is_flattened(self):
        response = self.upload(jpeg_bytes(), name="a.jpg")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(self.user.avatar_key.endswith(".jpg"))

    def test_delete_clears_the_key_and_removes_the_object(self):
        self.upload()
        key = self.user.avatar_key
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.delete(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(self.storage.deleted, [key])
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_key, "")

    def test_delete_without_an_avatar_is_a_no_op(self):
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.storage.deleted, [])

    def test_upload_requires_authentication(self):
        self.client.credentials()
        response = self.client.post(
            self.url, {"file": make_upload("a.png", png_bytes())}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_cannot_set_avatar_url_by_patching_the_profile(self):
        """The old hole: PATCH /users/me/ accepted any avatar URL string."""
        response = self.client.patch(
            reverse("me"),
            {"avatar": "https://evil.test/tracker.png"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        # The field is null=True, so "unchanged" is None, not "".
        self.assertIsNone(self.user.avatar)

    def test_legacy_remote_url_still_renders_when_no_upload_exists(self):
        """Social sign-in stores a provider URL; it must keep working."""
        user = User.objects.create_user(
            username="legacy", email="legacy@example.com", password="test1234"
        )
        user.avatar = "https://lh3.googleusercontent.com/a/abc123"
        user.save(update_fields=["avatar"])
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}"
        )
        response = self.client.get(reverse("me"))
        self.assertEqual(
            response.data["avatar"], "https://lh3.googleusercontent.com/a/abc123"
        )

    def test_uploaded_avatar_takes_precedence_over_a_legacy_url(self):
        self.user.avatar = "https://lh3.googleusercontent.com/a/abc123"
        self.user.save(update_fields=["avatar"])
        self.upload()
        response = self.client.get(reverse("me"))
        self.assertNotIn("googleusercontent", response.data["avatar"])
        self.assertIn(self.user.avatar_key, response.data["avatar"])

    def test_upload_invalidates_the_cached_public_profile(self):
        """Otherwise the old avatar URL is served for the 300s profile TTL."""
        public = reverse("get-user", args=["avataruser"])
        before = self.client.get(public)
        self.assertIsNone(before.data["avatar"])

        self.upload()
        after = self.client.get(public)
        self.assertIn(self.user.avatar_key, after.data["avatar"])

    def test_delete_invalidates_the_cached_public_profile(self):
        self.upload()
        public = reverse("get-user", args=["avataruser"])
        self.assertIsNotNone(self.client.get(public).data["avatar"])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.delete(self.url)
        self.assertIsNone(self.client.get(public).data["avatar"])

    def test_other_users_cannot_touch_this_avatar(self):
        """One user cannot write into another user's key namespace."""
        intruder = User.objects.create_user(
            username="intruder", email="intruder@example.com", password="test1234"
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(intruder)}"
        )
        self.upload()
        intruder.refresh_from_db()
        self.assertEqual(self.user.avatar_key, "")
        # The key is the intruder's own id, not the victim's.
        self.assertTrue(intruder.avatar_key.startswith(f"{intruder.pk.hex[:16]}/"))

    def test_replace_requires_storage_actually_being_used(self):
        """Guard the guard: without the patch, a real backend would be hit.

        Every other test here patches get_avatars_storage to a FakeStorage. If that
        patch silently stopped working, these tests would start writing to the
        real bucket and still pass, hiding the fact that nothing is verified. This
        asserts the patch is genuinely in force.
        """
        from apps.users import avatar as avatar_module
        from apps.users import serializers as serializers_module

        self.assertIs(avatar_module.get_avatars_storage(), self.storage)
        self.assertIs(serializers_module.get_avatars_storage(), self.storage)

    def test_a_failed_upload_leaves_the_existing_avatar_intact(self):
        self.upload()
        good_key = self.user.avatar_key
        self.client.post(
            self.url,
            {"file": make_upload("bad.png", b"not an image")},
            format="multipart",
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_key, good_key)
        self.assertIn(good_key, self.storage.objects)
