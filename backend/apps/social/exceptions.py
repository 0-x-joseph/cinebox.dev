class SocialError(Exception):
    pass


class BlockError(SocialError):
    pass


class CannotBlockSelfError(BlockError):
    pass


class AlreadyBlockedError(BlockError):
    pass


class NotBlockedError(BlockError):
    pass
