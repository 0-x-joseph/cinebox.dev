class PostError(Exception):
    """Base exception for posts services."""


class PostNotFound(PostError):
    pass


class InvalidParentError(PostError):
    pass


class DepthLimitExceeded(PostError):
    pass


class MediaMismatchError(PostError):
    pass


class InvalidPostDataError(PostError):
    pass


class NotPostAuthorError(PostError):
    pass
