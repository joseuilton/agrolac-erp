"""Current user and role-based authorization (convention C1, rules RN01/RN02)."""

from __future__ import annotations

import functools
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable, TypeVar

from app.core.errors import PermissionDenied

ROLES = ("admin", "manager", "production", "sales", "finance")

F = TypeVar("F", bound=Callable)


@dataclass(frozen=True)
class CurrentUser:
    id: int
    email: str
    name: str
    role: str


_override: ContextVar[CurrentUser | None] = ContextVar("current_user_override", default=None)


def set_current_user(user: CurrentUser | None):
    """Define the acting user outside Streamlit (scripts, tests). Returns a reset token."""
    return _override.set(user)


def reset_current_user(token) -> None:
    _override.reset(token)


def current_user() -> CurrentUser | None:
    user = _override.get()
    if user is not None:
        return user
    try:
        import streamlit as st

        return st.session_state.get("user")
    except Exception:
        return None


def require_user() -> CurrentUser:
    user = current_user()
    if user is None:
        raise PermissionDenied("Sessão expirada. Entre novamente no sistema.")
    return user


def current_user_id() -> int | None:
    user = current_user()
    return user.id if user else None


def has_role(*roles: str) -> bool:
    user = current_user()
    return user is not None and (user.role == "admin" or user.role in roles)


def require_role(*roles: str) -> Callable[[F], F]:
    """Decorator for service functions. ``admin`` is always allowed."""

    def decorator(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            user = require_user()
            if user.role != "admin" and user.role not in roles:
                raise PermissionDenied()
            return fn(*args, **kwargs)

        wrapper.allowed_roles = ("admin", *roles)  # type: ignore[attr-defined]
        return wrapper  # type: ignore[return-value]

    return decorator


# Role groups reused by services and navigation (docs/02 §1 permission matrix)
ALL = ROLES
MGMT = ("manager",)
