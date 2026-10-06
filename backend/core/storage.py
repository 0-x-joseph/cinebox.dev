"""Object storage helpers.

Three storage aliases are configured in ``core.settings.STORAGES``, all pointing
at the same SeaweedFS bucket but distinguished by key prefix:

``default``
    Avatars. Publicly readable, because an ``<img>`` tag cannot present a
    credential and avatars appear in the public profile serializer.
``staticfiles``
    Collected static assets. Django picks this alias up automatically.
``gdpr_exports``
    Personal data exports. **Never** public. Selected explicitly so it cannot be
    reached by accident, and read only via a presigned URL or the authenticated
    download endpoint.
"""

from django.core.files.storage import storages


def get_avatars_storage():
    """Public avatar storage (``STORAGES["default"]``)."""
    return storages["default"]


def get_static_storage():
    """Collected static assets (``STORAGES["staticfiles"]``)."""
    return storages["staticfiles"]


def get_gdpr_exports_storage():
    """Private export storage (``STORAGES["gdpr_exports"]``)."""
    return storages["gdpr_exports"]
