"""SQL for users, settings and the audit log."""

from __future__ import annotations

from datetime import date

from app.core.db import UnitOfWork


def list_users(uow: UnitOfWork, role: str | None, active: bool | None) -> list[dict]:
    return uow.all(
        """select id, email, name, role, active, last_login_at, created_at from app_user
           where (cast(:r as text) is null or role = :r)
             and (cast(:act as boolean) is null or active = :act)
           order by active desc, name""",
        r=role,
        act=active,
    )


def active_admins(uow: UnitOfWork, exclude_id: int | None = None) -> int:
    return uow.scalar(
        """select count(*) from app_user where role = 'admin' and active
             and (cast(:ex as bigint) is null or id <> :ex)""",
        ex=exclude_id,
    )


def list_settings(uow: UnitOfWork) -> list[dict]:
    return uow.all(
        """select s.*, u.name as updated_by_name from setting s
           left join app_user u on u.id = s.updated_by
           order by s.group_name, s.key"""
    )


def get_setting(uow: UnitOfWork, key: str, lock: bool = False) -> dict:
    return uow.one_or_404(
        f"select * from setting where key = :k {'for update' if lock else ''}",
        f"Parâmetro '{key}' não encontrado.",
        k=key,
    )


def update_setting(uow: UnitOfWork, key: str, value: str, user_id: int | None) -> None:
    uow.execute(
        "update setting set value = :v, updated_at = now(), updated_by = :u where key = :k",
        v=value,
        u=user_id,
        k=key,
    )


def list_audit(uow: UnitOfWork, start: date, end: date, user_id: int | None, entity: str | None,
               action: str | None, limit: int) -> list[dict]:
    return uow.all(
        """select a.id, a.occurred_at, a.user_id, u.name as user_name, u.email as user_email,
                  a.action, a.entity, a.entity_id, a.details
           from audit_log a left join app_user u on u.id = a.user_id
           where cast(a.occurred_at as date) between :s and :e
             and (cast(:uid as bigint) is null or a.user_id = :uid)
             and (cast(:ent as text) is null or a.entity = :ent)
             and (cast(:act as text) is null or a.action = :act)
           order by a.occurred_at desc, a.id desc
           limit :lim""",
        s=start,
        e=end,
        uid=user_id,
        ent=entity,
        act=action,
        lim=limit,
    )


def audit_entities(uow: UnitOfWork) -> list[str]:
    return [r["entity"] for r in uow.all("select distinct entity from audit_log order by entity")]
