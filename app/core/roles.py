"""Role and permission enumerations."""
from enum import Enum

class UserRole(str, Enum):
    """Base roles in the system."""

    STUDENT = "student"
    PARENT = "parent"
    TEACHER = "teacher"
    NOVICE = "novice"
    ADMIN = "admin"

    @classmethod
    def non_admin_roles(cls) -> set["UserRole"]:
        """Roles allowed for self-registration."""
        return {cls.STUDENT, cls.PARENT, cls.TEACHER, cls.NOVICE}

    SUPERADMIN = "superadmin"
    DEPUTY_ADMIN = "deputy_admin"

class AdminPermission(str, Enum):
    """
    Fine-grained permissions that superadmin / deputy can grant to other admins.

    Superadmin implicitly has every permission.
    Deputy admin can grant permissions except MANAGE_SUPERADMINS.
    """

    VIEW_USERS = "view_users"
    CREATE_USERS = "create_users"
    EDIT_USERS = "edit_users"
    DELETE_USERS = "delete_users"

    ASSIGN_ROLES = "assign_roles"
    MANAGE_ADMINS = "manage_admins"
    MANAGE_SUPERADMINS = "manage_superadmins"

    VIEW_REPORTS = "view_reports"
    MANAGE_CLASSES = "manage_classes"
    MANAGE_SUBJECTS = "manage_subjects"
    MANAGE_HOMEWORK_LOCKS = "manage_homework_locks"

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

NOVICE_TRIAL_DAYS = 2
