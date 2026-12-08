"""AUT-01..03 — authentication against the ``app_user`` table (RN01)."""

from __future__ import annotations

from app.core import audit
from app.core.auth import CurrentUser
from app.core.db import UnitOfWork
from app.services import stock_core


def authenticate(email: str, name: str | None) -> CurrentUser | None:
    """Map the Google account to an application user.

    * empty user table → first login becomes ``admin`` (bootstrap);
    * unknown or inactive e-mail → ``None`` (access denied, logged).
    """
    email = (email or "").strip().lower()
    if not email:
        return None
    with UnitOfWork() as uow:
        total = uow.scalar("select count(*) from app_user")
        if total == 0:
            user_id = uow.insert(
                "app_user", {"email": email, "name": name or email.split("@")[0], "role": "admin"}
            )
            audit.log(uow, "create", "app_user", user_id, {"bootstrap": True}, user_id=user_id)

        row = uow.one("select id, email, name, role, active from app_user where email = :e", e=email)
        if row is None or not row["active"]:
            audit.log(uow, "login_denied", "app_user", row["id"] if row else None, {"email": email}, user_id=None)
            return None

        uow.execute("update app_user set last_login_at = now() where id = :id", id=row["id"])
        audit.log(uow, "login", "app_user", row["id"], user_id=row["id"])
        stock_core.refresh_expired(uow)  # RN20 runs on every login
        return CurrentUser(id=row["id"], email=row["email"], name=row["name"], role=row["role"])
