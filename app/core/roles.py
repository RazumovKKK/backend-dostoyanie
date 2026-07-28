"""Role and permission enumerations."""
from enum import Enum


class UserRole(str, Enum):
    """Base roles in the system."""

    STUDENT = "student"      # student
    PARENT = "parent"        # parent
    TEACHER = "teacher"      # teacher
    NOVICE = "novice"        # novice - 2-day trial
    ADMIN = "admin"          # administrator

    @classmethod
    def non_admin_roles(cls) -> set["UserRole"]:
        """Roles allowed for self-registration."""
        return {cls.STUDENT, cls.PARENT, cls.TEACHER, cls.NOVICE}

    # Elevated admin tiers
    SUPERADMIN = "superadmin"        # superadmin
    DEPUTY_ADMIN = "deputy_admin"    # deputy superadmin


class AdminPermission(str, Enum):
    """
    Fine-grained permissions that superadmin / deputy can grant to other admins.

    Superadmin implicitly has every permission.
    Deputy admin can grant permissions except MANAGE_SUPERADMINS.
    """

    # User management
    VIEW_USERS = "view_users"
    CREATE_USERS = "create_users"
    EDIT_USERS = "edit_users"
    DELETE_USERS = "delete_users"

    # Role management
    ASSIGN_ROLES = "assign_roles"
    MANAGE_ADMINS = "manage_admins"              # can grant/revoke admin permissions
    MANAGE_SUPERADMINS = "manage_superadmins"    # superadmin-only

    # Content (reserved for future stages)
    VIEW_REPORTS = "view_reports"
    MANAGE_CLASSES = "manage_classes"
    MANAGE_SUBJECTS = "manage_subjects"
    MANAGE_HOMEWORK_LOCKS = "manage_homework_locks"


# Default permission sets per admin tier
SUPERADMIN_PERMISSIONS: set[AdminPermission] = set(AdminPermission)

DEPUTY_ADMIN_PERMISSIONS: set[AdminPermission] = {
    AdminPermission.VIEW_USERS,
    AdminPermission.CREATE_USERS,
    AdminPermission.EDIT_USERS,
    AdminPermission.DELETE_USERS,
    AdminPermission.ASSIGN_ROLES,
    AdminPermission.MANAGE_ADMINS,
    AdminPermission.VIEW_REPORTS,
    AdminPermission.MANAGE_CLASSES,
    AdminPermission.MANAGE_SUBJECTS,
    AdminPermission.MANAGE_HOMEWORK_LOCKS,
}

DEFAULT_ADMIN_PERMISSIONS: set[AdminPermission] = {
    AdminPermission.VIEW_USERS,
}

# Trial period duration for NOVICE role (in days)
NOVICE_TRIAL_DAYS = 2
