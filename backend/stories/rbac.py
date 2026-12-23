"""Roles and permissions (RBAC). The code asks for a permission; which role has it is data.

A permission belongs to one side: readers' accounts, or staff accounts (the admin login).
An account without a chosen role is an "author", or an "admin" when it is staff.
"""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import Role, UserRole

# code -> (what it allows, is it for staff?)
PERMISSIONS = {
    "story.write": ("Write and edit their own stories", False),
    "story.rate": ("Rate stories", False),
    "comment.write": ("Write and edit comments", False),
    "comment.vote": ("Give thumbs up and down", False),
    "comment.report": ("Report comments", False),
    "author.follow": ("Follow authors", False),
    "user.manage": ("See and delete users", True),
    "story.manage": ("Edit, unpublish and delete any story", True),
    "comment.delete_any": ("Delete any comment", True),
    "review.decide": ("Approve or reject held stories and comments", True),
    "policy.edit": ("Write and change rules", True),
    "log.view": ("Read the rule log", True),
    "settings.manage": ("Change settings and genres", True),
    "role.manage": ("Change roles and give them to people", True),
}
LOCKED = "admin"  # always has every staff permission, so nobody can lock everyone out


def side(staff):
    return {code for code, (_, for_staff) in PERMISSIONS.items() if for_staff == staff}


def role_of(user):
    chosen = UserRole.objects.filter(user=user).select_related("role").first()
    if chosen and chosen.role.staff == user.is_staff:
        return chosen.role
    return Role.objects.get(name=LOCKED if user.is_staff else "author")


def role_permissions(role):
    if role.name == LOCKED:
        return side(True)
    return set(role.permissions) & side(role.staff)


def permissions_of(user):
    if not user or not user.is_authenticated:
        return set()
    if user.is_superuser and user.is_staff:
        return side(True)
    return role_permissions(role_of(user))


def can(code):
    """A permission class: the view needs this permission."""
    class Can(BasePermission):
        message = f"Your role does not allow this: {PERMISSIONS[code][0].lower()}."

        def has_permission(self, request, view):
            return code in permissions_of(request.user)

    return Can


def author_can(code):
    """Anyone reads. Writing needs the permission; changing needs to be the author too."""
    class AuthorCan(can(code)):
        def has_permission(self, request, view):
            if request.method in SAFE_METHODS:
                return True
            user = request.user
            if request.method == "DELETE":  # you may always remove your own
                return bool(user.is_authenticated and not user.is_staff)
            return super().has_permission(request, view)

        def has_object_permission(self, request, view, obj):
            return request.method in SAFE_METHODS or obj.author == request.user

    return AuthorCan
