import unittest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.api.routes.data_transfer import get_data_transfer_service
from app.services.data_transfer import DataTransferValidationError
from app.core.auth import get_current_user_id, create_internal_token
from app.core.config import get_settings


class ApiDataTransferTests(unittest.TestCase):
    def setUp(self):
        self.mock_service = MagicMock()
        app.dependency_overrides[get_data_transfer_service] = lambda: self.mock_service
        app.dependency_overrides[get_current_user_id] = lambda: "u1"
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_export_json_endpoint(self):
        self.mock_service.export_data.return_value = ('{"user_id": "u1"}', "application/json")
        response = self.client.get("/ai/data/export?data_type=all&format=json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assertIn("user_u1_all.json", response.headers["content-disposition"])
        self.assertEqual(response.text, '{"user_id": "u1"}')
        self.mock_service.export_data.assert_called_once_with(user_id="u1", data_type="all", format="json")

    def test_export_csv_endpoint(self):
        self.mock_service.export_data.return_value = ("user_id,tmdb_id\nu1,100", "text/csv; charset=utf-8")
        response = self.client.get("/ai/data/export?data_type=interactions&format=csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.headers["content-type"])
        self.assertIn("user_u1_interactions.csv", response.headers["content-disposition"])

    def test_export_validation_error(self):
        self.mock_service.export_data.side_effect = DataTransferValidationError("Unsupported format")
        response = self.client.get("/ai/data/export?format=json")
        self.assertEqual(response.status_code, 400)

    def test_export_unauthorized_fails_401(self):
        app.dependency_overrides.pop(get_current_user_id, None)
        response = self.client.get("/ai/data/export?format=json")
        self.assertEqual(response.status_code, 401)
        self.assertIn("Missing internal authentication token", response.json()["detail"])

    def test_import_json_endpoint(self):
        self.mock_service.import_data.return_value = {
            "status": "success",
            "imported_interactions": 3,
            "imported_conversations": 2,
        }
        payload = '{"user_id": "u1", "interactions": []}'
        response = self.client.post(
            "/ai/data/import?format=json",
            content=payload,
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["imported_interactions"], 3)
        self.assertEqual(data["imported_conversations"], 2)
        self.mock_service.import_data.assert_called_once_with(
            raw_content=payload.encode("utf-8"),
            format="json",
            target_user_id="u1",
        )

    def test_import_unauthorized_fails_401(self):
        app.dependency_overrides.pop(get_current_user_id, None)
        response = self.client.post("/ai/data/import?format=json", content="{}")
        self.assertEqual(response.status_code, 401)
        self.assertIn("Missing internal authentication token", response.json()["detail"])

    def test_import_validation_error(self):
        self.mock_service.import_data.side_effect = DataTransferValidationError("Malformed data")
        response = self.client.post("/ai/data/import?format=json", content="bad payload")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Malformed data", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
