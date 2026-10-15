import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    avatar = models.URLField(max_length=500, null=True, blank=True)
    avatar_key = models.CharField(max_length=255, blank=True, default="")
    bio = models.TextField()
    date_of_birth = models.DateField(null=True, blank=True)

    display_name = models.CharField(max_length=50, blank=True)

    is_private = models.BooleanField(default=False)

    language = models.CharField(max_length=10, default="en")
    timezone = models.CharField(max_length=50, default="UTC")

    followers_count = models.IntegerField(default=0)
    following_count = models.IntegerField(default=0)

    last_active = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_email_verified(self) -> bool:
        from allauth.account.models import EmailAddress

        return EmailAddress.objects.filter(user=self, verified=True).exists()

    def __str__(self):
        return self.username
