class ReactionError(Exception):
    """Base exception for reactions services."""


class InvalidVoteError(ReactionError):
    pass
