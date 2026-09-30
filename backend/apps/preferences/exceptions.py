class MediaPreferenceError(Exception):
    """Base exception for MediaPreference services."""


class InvalidRateError(MediaPreferenceError):
    pass


class MediaPreferenceNotFound(MediaPreferenceError):
    pass
