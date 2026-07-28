"""Unit tests for authentication and permission logic.

These tests cover pure, self-contained logic (password hashing, JWT tokens,
role/permission rules and request validation) and need no database or running
application.
"""
from datetime import timedelta

import pytest
from jose import JWTError
from pydantic import ValidationError

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.core.roles import (
    UserRole,
    AdminPermission,
    SUPERADMIN_PERMISSIONS,
    DEPUTY_ADMIN_PERMISSIONS,
    DEFAULT_ADMIN_PERMISSIONS,
)
from app.schemas.auth import RegisterRequest, LoginRequest


# --- Password hashing ---

def test_password_hash_roundtrip():
    hashed = hash_password("s3cret-password")
    assert hashed != "s3cret-password"
    assert verify_password("s3cret-password", hashed) is True


def test_password_verify_rejects_wrong_password():
    hashed = hash_password("correct horse battery staple")
    assert verify_password("wrong password", hashed) is False


def test_password_hash_is_salted():
    # The same password hashed twice must produce different hashes.
    assert hash_password("same-password") != hash_password("same-password")


# --- JWT tokens ---

def test_access_token_roundtrip():
    token = create_access_token(subject=42)
    payload = decode_token(token)
    assert payload["sub"] == "42"
    assert payload["type"] == "access"


def test_access_token_carries_extra_claims():
    token = create_access_token(subject="user@example.com", extra={"role": "teacher"})
    payload = decode_token(token)
    assert payload["role"] == "teacher"


def test_refresh_token_has_refresh_type():
    payload = decode_token(create_refresh_token(subject=7))
    assert payload["sub"] == "7"
    assert payload["type"] == "refresh"


def test_tampered_token_is_rejected():
    token = create_access_token(subject=1)
    with pytest.raises(JWTError):
        decode_token(token + "tampered")


def test_expired_token_is_rejected():
    token = create_access_token(subject=1, expires_delta=timedelta(seconds=-1))
    with pytest.raises(JWTError):
        decode_token(token)


# --- Roles and permissions ---

def test_self_registration_roles_exclude_admins():
    non_admin = UserRole.non_admin_roles()
    assert non_admin == {UserRole.STUDENT, UserRole.PARENT, UserRole.TEACHER, UserRole.NOVICE}
    assert UserRole.ADMIN not in non_admin
    assert UserRole.SUPERADMIN not in non_admin


def test_superadmin_has_every_permission():
    assert SUPERADMIN_PERMISSIONS == set(AdminPermission)


def test_deputy_cannot_manage_superadmins():
    assert AdminPermission.MANAGE_SUPERADMINS not in DEPUTY_ADMIN_PERMISSIONS
    assert AdminPermission.MANAGE_ADMINS in DEPUTY_ADMIN_PERMISSIONS


def test_default_admin_can_only_view_users():
    assert DEFAULT_ADMIN_PERMISSIONS == {AdminPermission.VIEW_USERS}


def test_role_enum_values():
    assert UserRole.STUDENT.value == "student"
    assert UserRole.DEPUTY_ADMIN.value == "deputy_admin"


# --- Request validation ---

def test_register_request_valid():
    req = RegisterRequest(
        email="student@example.com",
        password="strong-password",
        full_name="Ivan Petrov",
    )
    assert req.role == UserRole.STUDENT  # default role
    assert req.child_ids is None


def test_register_request_rejects_short_password():
    with pytest.raises(ValidationError):
        RegisterRequest(email="a@example.com", password="short", full_name="Name")


def test_register_request_rejects_invalid_email():
    with pytest.raises(ValidationError):
        RegisterRequest(email="not-an-email", password="strong-password", full_name="Name")


def test_login_request_rejects_short_password():
    with pytest.raises(ValidationError):
        LoginRequest(email="a@example.com", password="123")
