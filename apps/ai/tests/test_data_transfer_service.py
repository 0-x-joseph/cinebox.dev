import json
import unittest
from unittest.mock import MagicMock

from app.services.data_transfer import DataTransferService, DataTransferValidationError


class DataTransferServiceTests(unittest.TestCase):
    def setUp(self):
        self.mock_interaction_repo = MagicMock()
        self.mock_conversation_repo = MagicMock()
        self.service = DataTransferService(
            interaction_repo=self.mock_interaction_repo,
            conversation_repo=self.mock_conversation_repo,
        )

    def test_export_json_all(self):
        self.mock_interaction_repo.get_user_interactions.return_value = [
            {"user_id": "u1", "tmdb_id": 100, "content_type": "movie", "action": "like", "rating_value": None, "created_at": "2026-08-21 12:00:00"}
        ]
        self.mock_conversation_repo.get_user_conversations.return_value = [
            {"id": 1, "conversation_id": "00000000-0000-0000-0000-000000000001", "user_id": "u1", "role": "user", "content": "Hi", "created_at": "2026-08-21 12:01:00"}
        ]

        content, mime_type = self.service.export_data("u1", data_type="all", format="json")
        self.assertEqual(mime_type, "application/json")
        data = json.loads(content)
        self.assertEqual(data["user_id"], "u1")
        self.assertEqual(len(data["interactions"]), 1)
        self.assertEqual(len(data["conversations"]), 1)
        self.assertEqual(data["interactions"][0]["tmdb_id"], 100)

    def test_export_csv_interactions(self):
        self.mock_interaction_repo.get_user_interactions.return_value = [
            {"user_id": "u1", "tmdb_id": 100, "content_type": "movie", "action": "like", "rating_value": None, "created_at": "2026-08-21 12:00:00"}
        ]
        content, mime_type = self.service.export_data("u1", data_type="interactions", format="csv")
        self.assertEqual(mime_type, "text/csv")
        self.assertIn("user_id,tmdb_id,content_type,action,rating_value,created_at", content)
        self.assertIn("u1,100,movie,like", content)

    def test_export_xml_all(self):
        self.mock_interaction_repo.get_user_interactions.return_value = [
            {"user_id": "u1", "tmdb_id": 100, "content_type": "movie", "action": "like", "rating_value": None, "created_at": "2026-08-21 12:00:00"}
        ]
        self.mock_conversation_repo.get_user_conversations.return_value = [
            {"id": 1, "conversation_id": "00000000-0000-0000-0000-000000000001", "user_id": "u1", "role": "user", "content": "Hi", "created_at": "2026-08-21 12:01:00"}
        ]
        content, mime_type = self.service.export_data("u1", data_type="all", format="xml")
        self.assertEqual(mime_type, "application/xml")
        self.assertIn("<interactions>", content)
        self.assertIn("<conversations>", content)
        self.assertIn("<tmdb_id>100</tmdb_id>", content)

    def test_import_json_success(self):
        self.mock_interaction_repo.bulk_insert_interactions.return_value = 1
        self.mock_conversation_repo.bulk_insert_conversations.return_value = 1

        payload = json.dumps({
            "user_id": "u1",
            "interactions": [
                {"tmdb_id": 200, "content_type": "movie", "action": "like"}
            ],
            "conversations": [
                {"conversation_id": "00000000-0000-0000-0000-000000000001", "role": "user", "content": "Recommend something"}
            ]
        })

        result = self.service.import_data(payload, format="json")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["imported_interactions"], 1)
        self.assertEqual(result["imported_conversations"], 1)

    def test_import_csv_success(self):
        self.mock_interaction_repo.bulk_insert_interactions.return_value = 1
        self.mock_conversation_repo.bulk_insert_conversations.return_value = 0

        csv_content = "user_id,tmdb_id,content_type,action,rating_value,created_at\nu2,300,movie,watchlist,,\n"
        result = self.service.import_data(csv_content, format="csv")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["imported_interactions"], 1)

    def test_import_xml_success(self):
        self.mock_interaction_repo.bulk_insert_interactions.return_value = 1
        self.mock_conversation_repo.bulk_insert_conversations.return_value = 0

        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
        <user_data user_id="u3">
          <interactions>
            <interaction>
              <tmdb_id>400</tmdb_id>
              <content_type>tv</content_type>
              <action>rate</action>
              <rating_value>8.5</rating_value>
            </interaction>
          </interactions>
        </user_data>
        """
        result = self.service.import_data(xml_content, format="xml")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["imported_interactions"], 1)

    def test_import_analytics_actions_success(self):
        self.mock_interaction_repo.bulk_insert_interactions.return_value = 1
        self.mock_conversation_repo.bulk_insert_conversations.return_value = 0
        payload = json.dumps({
            "user_id": "u1",
            "interactions": [
                {"tmdb_id": 550, "content_type": "movie", "action": "search_query"}
            ]
        })
        result = self.service.import_data(payload, format="json")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["imported_interactions"], 1)

    def test_import_validation_errors(self):
        # Invalid action
        bad_payload = json.dumps({
            "user_id": "u1",
            "interactions": [{"tmdb_id": 100, "action": "not_an_action"}]
        })
        with self.assertRaises(DataTransferValidationError):
            self.service.import_data(bad_payload, format="json")

        # Missing user_id
        bad_payload2 = json.dumps({
            "interactions": [{"tmdb_id": 100, "action": "like"}]
        })
        with self.assertRaises(DataTransferValidationError):
            self.service.import_data(bad_payload2, format="json")

        # Rating action without a score
        missing_rating = json.dumps({
            "user_id": "u1",
            "interactions": [{"tmdb_id": 100, "action": "rate"}],
        })
        with self.assertRaises(DataTransferValidationError):
            self.service.import_data(missing_rating, format="json")

        # Score supplied for a non-rating action
        unexpected_rating = json.dumps({
            "user_id": "u1",
            "interactions": [{"tmdb_id": 100, "action": "like", "rating_value": 8}],
        })
        with self.assertRaises(DataTransferValidationError):
            self.service.import_data(unexpected_rating, format="json")

        # Rating outside the documented 0-10 scale
        out_of_range_rating = json.dumps({
            "user_id": "u1",
            "interactions": [{"tmdb_id": 100, "action": "rate", "rating_value": 11}],
        })
        with self.assertRaises(DataTransferValidationError):
            self.service.import_data(out_of_range_rating, format="json")


if __name__ == "__main__":
    unittest.main()
