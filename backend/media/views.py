from rest_framework.response import Response
from rest_framework.decorators import api_view
from rest_framework import status

from media.clients import TMDBClient
from media.serializers import MediaSerializer
from media import services


@api_view(["GET"])
def get_movie(request, tmdb_id):
    try:
        client = TMDBClient()

        movie = services.get_or_create_movie(tmdb_id, client)

        serializer = MediaSerializer(movie)
        return Response(serializer.data, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
def get_tvshow(request, tmdb_id):
    try:
        client = TMDBClient()

        tv = services.get_or_create_tv(tmdb_id, client)

        serializer = MediaSerializer(tv)
        return Response(serializer.data, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
def search_movie(request, query):
    try:
        client = TMDBClient()

        movies = services.search_movies(query, client)

        return Response(movies, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
def search_tv(request, query):
    try:
        client = TMDBClient()

        tv = services.search_tv(query, client)

        return Response(tv, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
def search(request, query):
    try:
        client = TMDBClient()

        data = services.search_multi(query, client)

        return Response(data, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
def discover_movies(request):
    try:
        client = TMDBClient()

        data = services.discover_movies(client)

        return Response(data, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
def discover_tv(request):
    try:
        client = TMDBClient()

        data = services.discover_tv(client)

        return Response(data, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
def trending(request):
    try:
        client = TMDBClient()

        data = services.trending(client)

        return Response(data, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
def genres(request):
    try:
        client = TMDBClient()

        data = services.get_genres(client)

        return Response(data, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
