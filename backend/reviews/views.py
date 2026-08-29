from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.pagination import PageNumberPagination

from reviews.models import Review
from reviews.serializers import ReviewWriteSerializer, ReviewSerializer


# TODO: Decide what media id to choose (ether tmdb_id/pk) to link with Review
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

        return Response(ReviewSerializer(review).data, status=status.HTTP_201_CREATED)
    except Exception as e:
        print(e)
        return Response(
            {"errors": "Could not create review"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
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

            return Response(ReviewSerializer(review).data, status=status.HTTP_200_OK)

        return Response(
            {"error": serializer.errors}, status=status.HTTP_400_BAD_REQUEST
        )

    if request.method == "DELETE":
        if review.user != request.user:
            return Response(
                {"error": "You do not have permission to delete this review"},
                status=status.HTTP_403_FORBIDDEN,
            )
        review.delete()
        return Response(
            {"message": "Review deleted successfully."},
            status=status.HTTP_204_NO_CONTENT,
        )
