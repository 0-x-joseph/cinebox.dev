from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)

from apps.reviews.models import Review
from apps.reviews.serializers import (
    ReviewPageSerializer,
    ReviewSerializer,
    ReviewWriteSerializer,
)

from apps.activity.choices import EventType
from apps.activity.services import log_with_req

REVIEW_TAG = ["Reviews"]

REVIEW_ID_PARAM = [
    OpenApiParameter(
        "id",
        type=int,
        location=OpenApiParameter.PATH,
        description="Review ID",
        examples=[OpenApiExample("Review 1", value=1)],
    ),
]


# TODO: Decide what media id to choose (ether tmdb_id/pk) to link with Review
@extend_schema(
    tags=REVIEW_TAG,
    summary="Create a review",
    description=(
        "Adds a review for a media item. A user can review a given media item only once."
    ),
    request=ReviewWriteSerializer,
    responses={
        201: ReviewSerializer,
        400: OpenApiResponse(
            description="Validation error or this media item was already reviewed"
        ),
        500: OpenApiResponse(description="Could not create review"),
    },
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_review(request):
    if Review.objects.filter(
        user=request.user, media=request.data.get("media")
    ).exists():
        return Response(
            {"errors": "You already reviewed this media"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    serializer = ReviewWriteSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {"errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST
        )

    try:
        review = serializer.save(user=request.user)

        res_data = ReviewSerializer(review).data
        log_with_req(request, EventType.REVIEWED, res_data)
        return Response(res_data, status=status.HTTP_201_CREATED)
    except Exception as e:
        print(e)
        return Response(
            {"errors": "Could not create review"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@extend_schema(
    tags=REVIEW_TAG,
    summary="List reviews for a media item",
    description="Returns a paginated list of reviews for the given TMDB media ID, newest first.",
    parameters=[
        OpenApiParameter(
            "tmdb_id",
            type=int,
            location=OpenApiParameter.PATH,
            description="TMDB ID of the movie or TV show",
            examples=[OpenApiExample("Fight Club", value=550)],
        ),
    ],
    responses={
        200: ReviewPageSerializer,
        500: OpenApiResponse(description="Could not retrieve reviews"),
    },
)
@api_view(["GET"])
def list_reviews(request, tmdb_id):
    try:
        reviews = Review.objects.filter(media__tmdb_id=tmdb_id).order_by("-created_at")

        paginator = PageNumberPagination()
        paginator.page_size = 20
        result_page = paginator.paginate_queryset(reviews, request)

        if result_page is not None:
            serializer = ReviewSerializer(result_page, many=True)
            return paginator.get_paginated_response(serializer.data)
        serializer = ReviewSerializer(reviews, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
    except Exception:
        return Response(
            {"error": "Could not retrieve reviews"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@extend_schema(
    tags=REVIEW_TAG,
    summary="List reviews written by a user",
    description="Returns a paginated list of reviews written by the given username, newest first.",
    parameters=[
        OpenApiParameter(
            "username",
            type=str,
            location=OpenApiParameter.PATH,
            description="Username whose reviews to list",
            examples=[OpenApiExample("alice", value="alice")],
        ),
    ],
    responses={
        200: ReviewPageSerializer,
        500: OpenApiResponse(description="Could not retrieve reviews"),
    },
)
@api_view(["GET"])
def list_user_reviews(request, username):
    try:
        reviews = Review.objects.filter(user__username=username).order_by("-created_at")

        paginator = PageNumberPagination()
        paginator.page_size = 20
        result_page = paginator.paginate_queryset(reviews, request)

        if result_page is not None:
            serializer = ReviewSerializer(result_page, many=True)
            return paginator.get_paginated_response(serializer.data)
        serializer = ReviewSerializer(reviews, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
    except Exception:
        return Response(
            {"error": "Could not retrieve reviews"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@extend_schema(
    methods=["GET"],
    tags=REVIEW_TAG,
    summary="Get a review",
    parameters=REVIEW_ID_PARAM,
    responses={
        200: ReviewSerializer,
        404: OpenApiResponse(description="Review not found"),
    },
)
@extend_schema(
    methods=["PATCH"],
    tags=REVIEW_TAG,
    summary="Update a review",
    description="Updates a review. Only the review author can edit it.",
    parameters=REVIEW_ID_PARAM,
    request=ReviewWriteSerializer,
    responses={
        200: ReviewSerializer,
        400: OpenApiResponse(description="Validation error"),
        403: OpenApiResponse(description="User is not the review author"),
        404: OpenApiResponse(description="Review not found"),
    },
)
@extend_schema(
    methods=["DELETE"],
    tags=REVIEW_TAG,
    summary="Delete a review",
    description="Deletes a review. Only the review author can delete it.",
    parameters=REVIEW_ID_PARAM,
    responses={
        204: OpenApiResponse(description="Review deleted successfully"),
        403: OpenApiResponse(description="User is not the review author"),
        404: OpenApiResponse(description="Review not found"),
    },
)
@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def review_detail(request, pk):
    review = get_object_or_404(Review, pk=pk)
    if request.method == "GET":
        return Response(ReviewSerializer(review).data, status=status.HTTP_200_OK)

    if request.method == "PATCH":
        if review.user != request.user:
            return Response(
                {"error": "You do not have permission to edit this review"},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = ReviewWriteSerializer(review, data=request.data, partial=True)

        if serializer.is_valid():
            review = serializer.save()

            res_data = ReviewSerializer(review).data
            log_with_req(request, EventType.EDIT_REVIEW, res_data)
            return Response(res_data, status=status.HTTP_200_OK)

        return Response(
            {"error": serializer.errors}, status=status.HTTP_400_BAD_REQUEST
        )

    if request.method == "DELETE":
        if review.user != request.user:
            return Response(
                {"error": "You do not have permission to delete this review"},
                status=status.HTTP_403_FORBIDDEN,
            )
        res_data = ReviewSerializer(review).data
        review.delete()
        log_with_req(request, EventType.DELETE_REVIEW, res_data)
        return Response(
            {"message": "Review deleted successfully."},
            status=status.HTTP_204_NO_CONTENT,
        )
