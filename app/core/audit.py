"""Audit trail (rule RN37): every write operation is recorded."""

from __future__ import annotations

import json
from typing import Any

from app.core.auth import current_user_id
from app.core.db import UnitOfWork


def log(
    uow: UnitOfWork,
    action: str,
    entity: str,
    entity_id: int | None = None,
    details: dict[str, Any] | None = None,
    user_id: int | None = None,
) -> None:
    uow.execute(
        """
        insert into audit_log (user_id, action, entity, entity_id, details)
        values (:user_id, :action, :entity, :entity_id, cast(:details as jsonb))
        """,
        user_id=user_id if user_id is not None else current_user_id(),
        action=action,
        entity=entity,
        entity_id=entity_id,
        details=json.dumps(details, default=str, ensure_ascii=False) if details is not None else None,
    )
