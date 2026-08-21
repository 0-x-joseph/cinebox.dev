from __future__ import annotations
import psycopg

class ConversationRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    def add_message(self, conversation_id: str, user_id: str, role: str, content: str) -> None:
        """Add a new message to a conversation."""
        self._connection.execute(
            """
            INSERT INTO conversations (conversation_id, user_id, role, content)
            VALUES (%s, %s, %s, %s)
            """,
            (conversation_id, user_id, role, content)
        )
        self._connection.commit()

    def get_history(self, conversation_id: str, limit: int = 10) -> list[dict]:
        """Fetch the most recent messages for a conversation, ordered chronologically."""
        cursor = self._connection.execute(
            """
            SELECT role, content
            FROM (
                SELECT role, content, created_at
                FROM conversations
                WHERE conversation_id = %s
                ORDER BY created_at DESC
                LIMIT %s
            ) sub
            ORDER BY created_at ASC
            """,
            (conversation_id, limit)
        )
        return [
            {
                "role": row["role"],
                "content": row["content"]
            }
            for row in cursor.fetchall()
        ]
