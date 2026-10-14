import unittest
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, FastAPI, status
from fastapi.testclient import TestClient

from app.core.auth import create_internal_token, get_current_user_id
from app.core.config import Settings, get_settings


class AuthDependencyTests(unittest.TestCase):
    def setUp(self):
        self.secret = "test-super-secret-key-at-least-32-chars-long"
        self.settings = Settings(ai_service_secret=self.secret)

        self.app = FastAPI()

        @self.app.get("/protected")
        def protected_route(user_id: str = Depends(get_current_user_id)):
            return {"user_id": user_id}

        self.app.dependency_overrides[get_settings] = lambda: self.settings
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.clear()

    def test_valid_token_success(self):
        token = create_internal_token(user_id="user-42", secret=self.secret)
        response = self.client.get("/protected", headers={"X-Internal-Auth": token})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"user_id": "user-42"})

    def test_numeric_user_id_success(self):
        token = create_internal_token(user_id=12345, secret=self.secret)
        response = self.client.get("/protected", headers={"X-Internal-Auth": token})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"user_id": "12345"})

    def test_missing_header_raises_401(self):
        response = self.client.get("/protected")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("Missing internal authentication token", response.json()["detail"])

    def test_empty_header_raises_401(self):
        response = self.client.get("/protected", headers={"X-Internal-Auth": "   "})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("Missing internal authentication token", response.json()["detail"])

    def test_expired_token_raises_401(self):
        past = datetime.now(timezone.utc) - timedelta(seconds=120)
        expired_payload = {
            "user_id": "user-42",
            "iat": past,
            "exp": past + timedelta(seconds=30),
        }
        expired_token = jwt.encode(expired_payload, self.secret, algorithm="HS256")

        response = self.client.get("/protected", headers={"X-Internal-Auth": expired_token})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("Internal authentication token has expired", response.json()["detail"])

    def test_invalid_signature_raises_401(self):
        token_wrong_secret = create_internal_token(
            user_id="user-42", secret="wrong-secret-key-at-least-32-chars-long"
        )
        response = self.client.get("/protected", headers={"X-Internal-Auth": token_wrong_secret})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("Invalid internal authentication token", response.json()["detail"])

    def test_malformed_token_raises_401(self):
        response = self.client.get("/protected", headers={"X-Internal-Auth": "not.a.valid.jwt"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("Invalid internal authentication token", response.json()["detail"])

    def test_missing_user_id_claim_raises_401(self):
        now = datetime.now(timezone.utc)
        payload = {
            "sub": "some_subject",
            "exp": now + timedelta(seconds=60),
        }
        token = jwt.encode(payload, self.secret, algorithm="HS256")
        response = self.client.get("/protected", headers={"X-Internal-Auth": token})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("Internal token missing user_id", response.json()["detail"])

    def test_empty_user_id_claim_raises_401(self):
        now = datetime.now(timezone.utc)
        payload = {
            "user_id": "   ",
            "exp": now + timedelta(seconds=60),
        }
        token = jwt.encode(payload, self.secret, algorithm="HS256")
        response = self.client.get("/protected", headers={"X-Internal-Auth": token})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("Internal token missing user_id", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
