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
MEDIA_ID_PARAM = OpenApiParameter(
    name="media_id",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.PATH,
    description="ID of the media item.",
)

MIN_VOTES_PARAM = OpenApiParameter(
    name="min_votes",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=1,
    description="Minimum number of votes required.",
)

LIMIT_PARAM = OpenApiParameter(
    name="limit",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=10,
    description="Max number of results to return.",
)
