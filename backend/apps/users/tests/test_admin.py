from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.test import TestCase
from django.urls import reverse

from apps.users.models import User


class UserAdminTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username="admin", email="admin@example.com"
        )
        self.client.force_login(self.user)

    def test_user_is_registered_with_django_user_admin(self):
        self.assertTrue(admin.site.is_registered(User))
        self.assertIsInstance(admin.site.get_model_admin(User), UserAdmin)

    def test_user_list_add_and_change_pages_are_accessible(self):
        for url in (
            reverse("admin:users_user_changelist"),
            reverse("admin:users_user_add"),
            reverse("admin:users_user_change", args=[self.user.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
