"""Conversation history persistence."""

from __future__ import annotations

import psycopg


class ConversationRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    # -----------------------------------------------------------------------
    # Writes
    # -----------------------------------------------------------------------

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

    # -----------------------------------------------------------------------
    # Reads
    # -----------------------------------------------------------------------

    def get_history(
        self, conversation_id: str, user_id: str, limit: int = 10
    ) -> list[dict]:
        """Fetch one user's recent conversation messages in chronological order."""
        cursor = self._connection.execute(
            """
            SELECT role, content
            FROM (
                SELECT role, content, created_at
                FROM conversations
                WHERE conversation_id = %s AND user_id = %s
                ORDER BY created_at DESC
                LIMIT %s
            ) sub
            ORDER BY created_at ASC
            """,
            (conversation_id, user_id, limit),
        )
        return [
            {
                "role": row["role"],
                "content": row["content"]
            }
            for row in cursor.fetchall()
        ]

    def get_user_conversations(self, user_id: str, limit: int = 500) -> list[dict]:
        """Fetch all conversation turns for a user, ordered chronologically."""
        cursor = self._connection.execute(
            """
            SELECT id, conversation_id, user_id, role, content, created_at
            FROM conversations
            WHERE user_id = %s
            ORDER BY created_at ASC
            LIMIT %s
            """,
            (user_id, limit),
        )
        return [
            {
                "id": row["id"],
                "conversation_id": row["conversation_id"],
                "user_id": row["user_id"],
                "role": row["role"],
                "content": row["content"],
                "created_at": str(row["created_at"]) if row["created_at"] else None,
            }
            for row in cursor.fetchall()
        ]

    def bulk_insert_conversations(self, records: list[dict]) -> int:
        """Bulk insert conversation records and return the count inserted."""
        if not records:
            return 0
        with self._connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO conversations (conversation_id, user_id, role, content, created_at)
                VALUES (%(conversation_id)s, %(user_id)s, %(role)s, %(content)s, COALESCE(%(created_at)s::timestamp, CURRENT_TIMESTAMP))
                """,
                records,
            )
        self._connection.commit()
        return len(records)
