import os
import psycopg
from psycopg.rows import dict_row
import unittest

from app.repositories.catalog import CatalogRepository
from app.repositories.conversation import ConversationRepository

TEST_DB_URL = os.getenv("TEST_DB_URL", "postgresql://postgres:postgres@localhost:5432/postgres")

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
        
        history = self.repository.get_history(conv_id)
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
        
        history = self.repository.get_history(conv_id, limit=2)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["role"], "assistant")
        self.assertEqual(history[0]["content"], "Message 2")
        self.assertEqual(history[1]["role"], "user")
        self.assertEqual(history[1]["content"], "Message 3")

if __name__ == "__main__":
    unittest.main()
