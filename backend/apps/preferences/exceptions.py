class MediaPreferenceError(Exception):
    """Base exception for MediaPreference services."""


class InvalidRateError(MediaPreferenceError):
    pass


class MediaPreferenceNotFound(MediaPreferenceError):
    pass


class PreferenceMediaNotFound(MediaPreferenceError):
    def __init__(self, media_id):
        super().__init__(f"Media {media_id} not found.")
