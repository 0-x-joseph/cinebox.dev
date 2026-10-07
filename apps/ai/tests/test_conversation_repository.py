import os
import psycopg
from psycopg.rows import dict_row
import unittest

from app.core.db import validate_test_database
from app.repositories.catalog import CatalogRepository
from app.repositories.conversation import ConversationRepository

TEST_DB_URL = os.getenv("TEST_DB_URL", "postgresql://postgres:postgres@localhost:5432/cinebox_ai_test")

def is_postgres_available():
    try:
        with psycopg.connect(TEST_DB_URL):
            pass
        return True
    except Exception:
        return False

@unittest.skipUnless(is_postgres_available(), "PostgreSQL is not running on localhost")
class ConversationRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        validate_test_database(TEST_DB_URL)
        self.connection = psycopg.connect(TEST_DB_URL, row_factory=dict_row)
        self.connection.execute("DROP TABLE IF EXISTS conversations CASCADE")
        # Reuse init_schema to create the tables
        CatalogRepository(self.connection).init_schema()
        self.repository = ConversationRepository(self.connection)

    def tearDown(self) -> None:
        self.connection.close()

    def test_add_and_get_message(self):
        conv_id = "test-conv-123"
        user_id = "user-1"
        self.repository.add_message(conv_id, user_id, "user", "Hello")
        self.repository.add_message(conv_id, user_id, "assistant", "Hi there")
        
        history = self.repository.get_history(conv_id, user_id)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(history[0]["content"], "Hello")
        self.assertEqual(history[1]["role"], "assistant")
        self.assertEqual(history[1]["content"], "Hi there")

    def test_get_history_limit(self):
        conv_id = "test-conv-limit"
        user_id = "user-1"
        self.repository.add_message(conv_id, user_id, "user", "Message 1")
        self.repository.add_message(conv_id, user_id, "assistant", "Message 2")
        self.repository.add_message(conv_id, user_id, "user", "Message 3")
        
        history = self.repository.get_history(conv_id, user_id, limit=2)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["role"], "assistant")
        self.assertEqual(history[0]["content"], "Message 2")
        self.assertEqual(history[1]["role"], "user")
        self.assertEqual(history[1]["content"], "Message 3")

    def test_history_is_scoped_to_conversation_owner(self):
        conv_id = "shared-conversation-id"
        self.repository.add_message(conv_id, "user-1", "user", "Private message one")
        self.repository.add_message(conv_id, "user-2", "user", "Private message two")

        user_one_history = self.repository.get_history(conv_id, "user-1")
        user_two_history = self.repository.get_history(conv_id, "user-2")

        self.assertEqual(
            [message["content"] for message in user_one_history],
            ["Private message one"],
        )
        self.assertEqual(
            [message["content"] for message in user_two_history],
            ["Private message two"],
        )

    def test_get_user_conversations_and_bulk_insert(self):
        records = [
            {"conversation_id": "c1", "user_id": "user-bulk", "role": "user", "content": "Query 1", "created_at": None},
            {"conversation_id": "c1", "user_id": "user-bulk", "role": "assistant", "content": "Answer 1", "created_at": None},
            {"conversation_id": "c2", "user_id": "user-bulk", "role": "user", "content": "Query 2", "created_at": None},
        ]
        inserted = self.repository.bulk_insert_conversations(records)
        self.assertEqual(inserted, 3)

        user_messages = self.repository.get_user_conversations("user-bulk")
        self.assertEqual(len(user_messages), 3)
        self.assertEqual(user_messages[0]["content"], "Query 1")
        self.assertEqual(user_messages[1]["content"], "Answer 1")
        self.assertEqual(user_messages[2]["conversation_id"], "c2")


if __name__ == "__main__":
    unittest.main()
