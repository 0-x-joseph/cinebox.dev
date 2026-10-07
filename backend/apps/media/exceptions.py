class MediaException(Exception):
    def __init__(self, message: str, status_code: int = 503):
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


class MediaNotFoundError(MediaException):
    def __init__(self, media_type: str, tmdb_id: int):
        super().__init__(
            f"{media_type.capitalize()} with tmdb_id {tmdb_id} not found",
            status_code=404,
        )


class TMDBAPIError(MediaException):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(
            f"TMDB API error: {message}",
            status_code=status_code,
        )


class TMDBConnectionError(MediaException):
    def __init__(self, message: str = "Unable to connect to TMDB API"):
        super().__init__(
            message,
            status_code=503,
        )


class MediaValidationError(MediaException):
    def __init__(self, message: str):
        super().__init__(message, status_code=400)


class SearchQueryError(MediaException):
    def __init__(self, message: str):
        super().__init__(message, status_code=400)


class MediaServiceError(MediaException):
    pass
