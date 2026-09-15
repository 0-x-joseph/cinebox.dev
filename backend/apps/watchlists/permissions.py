from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsOwnerOrReadOnly(BasePermission):
    message = "You must be the owner to modify this resource."

    def has_permission(self, request, view):
        return True

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        return getattr(obj, "user", None) == request.user


class IsWatchlistOwner(BasePermission):
    message = "You must own this watchlist to perform this action."

    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        return getattr(obj, "user", None) == request.user


class IsWatchlistItemOwner(BasePermission):
    message = "You must own the watchlist containing this item."

    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        return getattr(obj, "watchlist", None) and obj.watchlist.user == request.user


from rest_framework.exceptions import PermissionDenied as DRFPermissionDenied


def enforce_object_permission(permission_class, request, obj):
    perm = permission_class()
    if not perm.has_object_permission(request, None, obj):
        raise DRFPermissionDenied(getattr(perm, "message", "Permission denied"))
