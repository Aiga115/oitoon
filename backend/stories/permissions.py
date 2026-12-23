from rest_framework.permissions import BasePermission


class IsNormalUser(BasePermission):
    """Logged in and NOT staff. Admins cannot use reader/author features."""
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and not user.is_staff)
