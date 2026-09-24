from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse

# Reusable responses
NOT_FOUND = OpenApiResponse(description="Resource not found.")
FORBIDDEN = OpenApiResponse(
    description="You do not have permission to perform this action."
)
UNAUTHORIZED = OpenApiResponse(
    description="Authentication credentials were not provided or are invalid."
)
VALIDATION_ERROR = OpenApiResponse(description="Validation error.")


# Reusable parameters
CONVERSATION_ID_PARAM = OpenApiParameter(
    name="conversation_id",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.PATH,
    description="ID of the conversation.",
)

LIMIT_PARAM = OpenApiParameter(
    name="limit",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=30,
    description="Max number of messages to return (1-100).",
)

OFFSET_PARAM = OpenApiParameter(
    name="offset",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=0,
    description="Number of messages to skip (newest first).",
)

USER_IDS_PARAM = OpenApiParameter(
    name="ids",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    description="Comma-separated user UUIDs, e.g. '?ids=<uuid1>,<uuid2>' (max 200).",
)
