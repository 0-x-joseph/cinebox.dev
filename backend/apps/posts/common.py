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
POST_ID_PARAM = OpenApiParameter(
    name="post_id",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.PATH,
    description="ID of the post.",
)

MEDIA_ID_PARAM = OpenApiParameter(
    name="media_id",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.PATH,
    description="ID of the media item (e.g. '123_movie').",
)

SORT_PARAM = OpenApiParameter(
    name="sort",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    default="hot",
    description="Feed ordering: 'hot' (reddit hot), 'top' (score desc), or 'new'.",
)

LIMIT_PARAM = OpenApiParameter(
    name="limit",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=20,
    description="Max number of results to return (1-100).",
)

OFFSET_PARAM = OpenApiParameter(
    name="offset",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=0,
    description="Number of results to skip.",
)
