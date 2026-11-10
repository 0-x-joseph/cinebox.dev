"""User data export and import in JSON, CSV and XML."""

from __future__ import annotations

import csv
import io
import json
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Literal

from app.repositories.conversation import ConversationRepository
from app.repositories.interaction import ALL_VALID_ACTIONS, InteractionRepository

VALID_ACTIONS = set(ALL_VALID_ACTIONS)
VALID_ROLES = {"user", "assistant", "system"}
VALID_CONTENT_TYPES = {"movie", "tv"}


class DataTransferValidationError(ValueError):
    """Raised when imported data fails format or schema validation."""


class DataTransferService:
    def __init__(
        self,
        interaction_repo: InteractionRepository,
        conversation_repo: ConversationRepository,
    ) -> None:
        self.interaction_repo = interaction_repo
        self.conversation_repo = conversation_repo

    # -----------------------------------------------------------------------
    # Export
    # -----------------------------------------------------------------------

    def export_data(
        self,
        user_id: str,
        data_type: Literal["all", "interactions", "conversations"] = "all",
        format: Literal["json", "csv", "xml"] = "json",
    ) -> tuple[str, str]:
        """
        Export user-owned interactions and/or conversations in JSON, CSV, or XML.
        Returns a tuple of (serialized_content, mime_type).
        """
        interactions = []
        conversations = []

        if data_type in ("all", "interactions"):
            raw_interactions = self.interaction_repo.get_user_interactions(user_id, limit=1000)
            for item in raw_interactions:
                interactions.append(
                    {
                        "user_id": item["user_id"],
                        "tmdb_id": int(item["tmdb_id"]),
                        "content_type": item["content_type"],
                        "action": item["action"],
                        "rating_value": item["rating_value"],
                        "created_at": str(item["created_at"]) if item["created_at"] else None,
                    }
                )

        if data_type in ("all", "conversations"):
            conversations = self.conversation_repo.get_user_conversations(user_id, limit=1000)

        if format == "json":
            return self._export_json(user_id, interactions, conversations, data_type), "application/json"
        elif format == "csv":
            return self._export_csv(user_id, interactions, conversations, data_type), "text/csv"
        elif format == "xml":
            return self._export_xml(user_id, interactions, conversations, data_type), "application/xml"
        else:
            raise DataTransferValidationError(f"Unsupported export format: {format}")

    def _export_json(
        self, user_id: str, interactions: list[dict], conversations: list[dict], data_type: str
    ) -> str:
        """Serialize exported records as JSON."""
        payload: dict[str, Any] = {
            "user_id": user_id,
            "exported_at": datetime.now(timezone.utc).isoformat(),
        }
        if data_type in ("all", "interactions"):
            payload["interactions"] = interactions
        if data_type in ("all", "conversations"):
            payload["conversations"] = conversations
        return json.dumps(payload, indent=2)

    def _export_csv(
        self, user_id: str, interactions: list[dict], conversations: list[dict], data_type: str
    ) -> str:
        """Serialize exported records as the canonical CSV table."""
        output = io.StringIO()
        if data_type == "interactions":
            writer = csv.DictWriter(
                output,
                fieldnames=["user_id", "tmdb_id", "content_type", "action", "rating_value", "created_at"],
            )
            writer.writeheader()
            for row in interactions:
                writer.writerow(row)
        elif data_type == "conversations":
            writer = csv.DictWriter(
                output,
                fieldnames=["conversation_id", "user_id", "role", "content", "created_at"],
            )
            writer.writeheader()
            for row in conversations:
                writer.writerow(
                    {
                        "conversation_id": row["conversation_id"],
                        "user_id": row["user_id"],
                        "role": row["role"],
                        "content": row["content"],
                        "created_at": row["created_at"],
                    }
                )
        else:  # all
            writer = csv.DictWriter(
                output,
                fieldnames=[
                    "record_type",
                    "user_id",
                    "conversation_id",
                    "tmdb_id",
                    "content_type",
                    "action",
                    "rating_value",
                    "role",
                    "content",
                    "created_at",
                ],
            )
            writer.writeheader()
            for row in interactions:
                writer.writerow(
                    {
                        "record_type": "interaction",
                        "user_id": row["user_id"],
                        "conversation_id": "",
                        "tmdb_id": row["tmdb_id"],
                        "content_type": row["content_type"],
                        "action": row["action"],
                        "rating_value": row["rating_value"] if row["rating_value"] is not None else "",
                        "role": "",
                        "content": "",
                        "created_at": row["created_at"],
                    }
                )
            for row in conversations:
                writer.writerow(
                    {
                        "record_type": "conversation",
                        "user_id": row["user_id"],
                        "conversation_id": row["conversation_id"],
                        "tmdb_id": "",
                        "content_type": "",
                        "action": "",
                        "rating_value": "",
                        "role": row["role"],
                        "content": row["content"],
                        "created_at": row["created_at"],
                    }
                )
        return output.getvalue()

    def _export_xml(
        self, user_id: str, interactions: list[dict], conversations: list[dict], data_type: str
    ) -> str:
        """Serialize exported records as XML."""
        root = ET.Element("user_data", {"user_id": user_id, "exported_at": datetime.now(timezone.utc).isoformat()})
        if data_type in ("all", "interactions"):
            interactions_elem = ET.SubElement(root, "interactions")
            for item in interactions:
                elem = ET.SubElement(interactions_elem, "interaction")
                ET.SubElement(elem, "tmdb_id").text = str(item["tmdb_id"])
                ET.SubElement(elem, "content_type").text = str(item["content_type"])
                ET.SubElement(elem, "action").text = str(item["action"])
                ET.SubElement(elem, "rating_value").text = (
                    str(item["rating_value"]) if item["rating_value"] is not None else ""
                )
                ET.SubElement(elem, "created_at").text = str(item["created_at"] or "")

        if data_type in ("all", "conversations"):
            conversations_elem = ET.SubElement(root, "conversations")
            for item in conversations:
                elem = ET.SubElement(conversations_elem, "message")
                ET.SubElement(elem, "conversation_id").text = str(item["conversation_id"])
                ET.SubElement(elem, "role").text = str(item["role"])
                ET.SubElement(elem, "content").text = str(item["content"])
                ET.SubElement(elem, "created_at").text = str(item["created_at"] or "")

        return ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")

    # -----------------------------------------------------------------------
    # Import
    # -----------------------------------------------------------------------

    def import_data(
        self,
        raw_content: str | bytes,
        format: Literal["json", "csv", "xml"] = "json",
        target_user_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Validate and bulk-load interaction/conversation records from JSON, CSV, or XML.
        """
        if isinstance(raw_content, bytes):
            text_content = raw_content.decode("utf-8")
        else:
            text_content = raw_content

        if not text_content.strip():
            raise DataTransferValidationError("Input payload is empty")

        if format == "json":
            interactions, conversations = self._parse_json_import(text_content)
        elif format == "csv":
            interactions, conversations = self._parse_csv_import(text_content)
        elif format == "xml":
            interactions, conversations = self._parse_xml_import(text_content)
        else:
            raise DataTransferValidationError(f"Unsupported import format: {format}")

        if not interactions and not conversations:
            raise DataTransferValidationError("No valid interaction or conversation records found in payload")

        if target_user_id is not None:
            user_id_str = str(target_user_id)
            for item in interactions:
                item["user_id"] = user_id_str
            for item in conversations:
                item["user_id"] = user_id_str

        imported_interactions = self.interaction_repo.bulk_insert_interactions(interactions)
        imported_conversations = self.conversation_repo.bulk_insert_conversations(conversations)

        return {
            "status": "success",
            "imported_interactions": imported_interactions,
            "imported_conversations": imported_conversations,
        }

    # -----------------------------------------------------------------------
    # Parsers
    # -----------------------------------------------------------------------

    def _parse_json_import(self, text_content: str) -> tuple[list[dict], list[dict]]:
        """Parse and validate JSON import records."""
        try:
            data = json.loads(text_content)
        except Exception as e:
            raise DataTransferValidationError(f"Invalid JSON format: {str(e)}") from e

        interactions = []
        conversations = []

        global_user_id = data.get("user_id")

        if "interactions" in data and isinstance(data["interactions"], list):
            for idx, item in enumerate(data["interactions"]):
                user_id = item.get("user_id") or global_user_id
                self._validate_interaction_item(item, user_id, idx)
                interactions.append(
                    {
                        "user_id": str(user_id),
                        "tmdb_id": int(item["tmdb_id"]),
                        "content_type": str(item.get("content_type", "movie")).lower(),
                        "action": str(item["action"]).lower(),
                        "rating_value": float(item["rating_value"]) if item.get("rating_value") is not None else None,
                        "created_at": item.get("created_at"),
                    }
                )

        if "conversations" in data and isinstance(data["conversations"], list):
            for idx, item in enumerate(data["conversations"]):
                user_id = item.get("user_id") or global_user_id
                self._validate_conversation_item(item, user_id, idx)
                conversations.append(
                    {
                        "conversation_id": str(item["conversation_id"]),
                        "user_id": str(user_id),
                        "role": str(item["role"]).lower(),
                        "content": str(item["content"]),
                        "created_at": item.get("created_at"),
                    }
                )

        return interactions, conversations

    def _parse_csv_import(self, text_content: str) -> tuple[list[dict], list[dict]]:
        """Parse and validate CSV import rows."""
        try:
            reader = csv.DictReader(io.StringIO(text_content.strip()))
        except Exception as e:
            raise DataTransferValidationError(f"Invalid CSV format: {str(e)}") from e

        interactions = []
        conversations = []

        for idx, row in enumerate(reader):
            record_type = row.get("record_type", "").strip().lower()
            if record_type == "interaction" or ("tmdb_id" in row and row.get("tmdb_id")):
                self._validate_interaction_item(row, row.get("user_id"), idx)
                interactions.append(
                    {
                        "user_id": str(row["user_id"]),
                        "tmdb_id": int(row["tmdb_id"]),
                        "content_type": str(row.get("content_type", "movie")).strip().lower(),
                        "action": str(row["action"]).strip().lower(),
                        "rating_value": float(row["rating_value"]) if row.get("rating_value") else None,
                        "created_at": row.get("created_at") or None,
                    }
                )
            elif record_type == "conversation" or ("conversation_id" in row and row.get("conversation_id")):
                self._validate_conversation_item(row, row.get("user_id"), idx)
                conversations.append(
                    {
                        "conversation_id": str(row["conversation_id"]).strip(),
                        "user_id": str(row["user_id"]).strip(),
                        "role": str(row["role"]).strip().lower(),
                        "content": str(row["content"]),
                        "created_at": row.get("created_at") or None,
                    }
                )

        return interactions, conversations

    def _parse_xml_import(self, text_content: str) -> tuple[list[dict], list[dict]]:
        """Parse and validate XML import records."""
        try:
            root = ET.fromstring(text_content)  # nosec B314
        except Exception as e:
            raise DataTransferValidationError(f"Invalid XML format: {str(e)}") from e

        global_user_id = root.attrib.get("user_id")
        interactions = []
        conversations = []

        # Find interaction elements
        for idx, item in enumerate(root.findall(".//interaction")):
            user_id = item.findtext("user_id") or global_user_id
            dict_item = {
                "tmdb_id": item.findtext("tmdb_id"),
                "content_type": item.findtext("content_type") or "movie",
                "action": item.findtext("action"),
                "rating_value": item.findtext("rating_value") or None,
                "created_at": item.findtext("created_at") or None,
            }
            self._validate_interaction_item(dict_item, user_id, idx)
            interactions.append(
                {
                    "user_id": str(user_id),
                    "tmdb_id": int(dict_item["tmdb_id"]),
                    "content_type": str(dict_item["content_type"]).lower(),
                    "action": str(dict_item["action"]).lower(),
                    "rating_value": float(dict_item["rating_value"]) if dict_item["rating_value"] else None,
                    "created_at": dict_item["created_at"],
                }
            )

        # Find message elements
        for idx, item in enumerate(root.findall(".//message")):
            user_id = item.findtext("user_id") or global_user_id
            dict_item = {
                "conversation_id": item.findtext("conversation_id"),
                "role": item.findtext("role"),
                "content": item.findtext("content"),
                "created_at": item.findtext("created_at") or None,
            }
            self._validate_conversation_item(dict_item, user_id, idx)
            conversations.append(
                {
                    "conversation_id": str(dict_item["conversation_id"]),
                    "user_id": str(user_id),
                    "role": str(dict_item["role"]).lower(),
                    "content": str(dict_item["content"]),
                    "created_at": dict_item["created_at"],
                }
            )

        return interactions, conversations

    # -----------------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------------

    def _validate_interaction_item(self, item: dict, user_id: Any, idx: int) -> None:
        """Validate one imported interaction row."""
        if not user_id:
            raise DataTransferValidationError(f"Interaction at index {idx} is missing required 'user_id'")
        if "tmdb_id" not in item or item["tmdb_id"] is None:
            raise DataTransferValidationError(f"Interaction at index {idx} is missing required 'tmdb_id'")
        try:
            tmdb_id = int(item["tmdb_id"])
        except (TypeError, ValueError) as e:
            raise DataTransferValidationError(f"Interaction at index {idx} has invalid 'tmdb_id': must be integer") from e
        if tmdb_id <= 0:
            raise DataTransferValidationError(
                f"Interaction at index {idx} has invalid 'tmdb_id': must be greater than 0"
            )

        content_type = str(item.get("content_type", "movie")).strip().lower()
        if content_type not in VALID_CONTENT_TYPES:
            raise DataTransferValidationError(
                f"Interaction at index {idx} has invalid content_type '{content_type}': must be 'movie' or 'tv'"
            )

        action = str(item.get("action", "")).strip().lower()
        if action not in VALID_ACTIONS:
            raise DataTransferValidationError(
                f"Interaction at index {idx} has invalid action '{action}': must be one of {sorted(VALID_ACTIONS)}"
            )

        raw_rating = item.get("rating_value")
        has_rating = raw_rating is not None and str(raw_rating).strip() != ""
        if action == "rate" and not has_rating:
            raise DataTransferValidationError(
                f"Interaction at index {idx} requires rating_value when action is 'rate'"
            )
        if action != "rate" and has_rating:
            raise DataTransferValidationError(
                f"Interaction at index {idx} only allows rating_value when action is 'rate'"
            )
        if has_rating:
            try:
                rating_value = float(raw_rating)
            except (TypeError, ValueError) as e:
                raise DataTransferValidationError(
                    f"Interaction at index {idx} has invalid rating_value: must be numeric"
                ) from e
            if not 0.0 <= rating_value <= 10.0:
                raise DataTransferValidationError(
                    f"Interaction at index {idx} has invalid rating_value: must be between 0 and 10"
                )

    def _validate_conversation_item(self, item: dict, user_id: Any, idx: int) -> None:
        """Validate one imported conversation row."""
        if not user_id:
            raise DataTransferValidationError(f"Conversation message at index {idx} is missing required 'user_id'")
        conv_id = str(item.get("conversation_id", "")).strip()
        if not conv_id:
            raise DataTransferValidationError(f"Conversation message at index {idx} is missing required 'conversation_id'")
        try:
            uuid.UUID(conv_id)
        except ValueError:
            raise DataTransferValidationError(f"Conversation message at index {idx} has invalid 'conversation_id': must be a valid UUID")
        role = str(item.get("role", "")).strip().lower()
        if role not in VALID_ROLES:
            raise DataTransferValidationError(
                f"Conversation message at index {idx} has invalid role '{role}': must be one of {sorted(VALID_ROLES)}"
            )
        if item.get("content") is None:
            raise DataTransferValidationError(f"Conversation message at index {idx} is missing 'content'")
