# from django.urls import reverse
# from rest_framework.test import APIClient, APITestCase
# from django.contrib.auth import get_user_model
#
# User = get_user_model()
#
#
# # Create your tests here.
# class FollowTest(APITestCase):
#     def setUp(self) -> None:
#         self.client = APIClient()
#
#         self.user1 = User.objects.create_user(username="test1", password="test1234")
#         self.user2 = User.objects.create_user(username="test2", password="test1234")
#
#         self.toggle_route = reverse("toggle-follow")
#         self.followers_list = reverse("followers-list", args=[self.user1.username])
#         self.following_list = reverse("following-list", args=[self.user1.username])
#         self.followers_count = reverse("followers-count", args=[self.user1.username])
#         self.following_count = reverse("following-count", args=[self.user1.username])
#
#     def test_toggle_follow(self):
#         res = self.client.post(self.toggle_route)
