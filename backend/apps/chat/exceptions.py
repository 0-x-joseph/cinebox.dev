class ChatError(Exception):
    """Base exception for chat services."""


class ConversationNotFound(ChatError):
    pass


class NotParticipantError(ChatError):
    pass


class BlockedUserError(ChatError):
    pass


class InvalidMessageError(ChatError):
    pass


class InvalidConversationError(ChatError):
    pass
