from rest_framework.permissions import BasePermission

from .models import User


class RolePermission(BasePermission):
    """Base permission checking active user status and allowed roles."""

    allowed_roles: tuple[str, ...] = ()

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role in self.allowed_roles
        )


class IsAdminRole(RolePermission):
    allowed_roles = (User.Role.ADMIN,)


class IsAuditorOrAdminRole(RolePermission):
    allowed_roles = (User.Role.AUDITOR, User.Role.ADMIN)


class IsTechnicianOrAdminRole(RolePermission):
    allowed_roles = (User.Role.TECHNICIAN, User.Role.ADMIN)
