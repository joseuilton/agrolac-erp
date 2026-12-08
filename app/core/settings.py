"""Typed access to the ``setting`` table (business-rule parameters, decision D10)."""

from __future__ import annotations

import time
from decimal import Decimal

from app.core.db import UnitOfWork, read

_CACHE: dict[str, str] = {}
_CACHE_AT: float = 0.0
_TTL_SECONDS = 60


def _load(uow: UnitOfWork | None = None) -> dict[str, str]:
    global _CACHE, _CACHE_AT
    if _CACHE and time.monotonic() - _CACHE_AT < _TTL_SECONDS:
        return _CACHE
    if uow is not None:
        rows = uow.all("select key, value from setting")
    else:
        with read() as r:
            rows = r.all("select key, value from setting")
    _CACHE = {row["key"]: row["value"] for row in rows}
    _CACHE_AT = time.monotonic()
    return _CACHE


def invalidate() -> None:
    global _CACHE_AT
    _CACHE_AT = 0.0


def get_text(key: str, default: str = "", uow: UnitOfWork | None = None) -> str:
    return _load(uow).get(key, default)


def get_decimal(key: str, default: str = "0", uow: UnitOfWork | None = None) -> Decimal:
    return Decimal(_load(uow).get(key, default) or default)


def get_int(key: str, default: int = 0, uow: UnitOfWork | None = None) -> int:
    return int(Decimal(_load(uow).get(key, str(default)) or default))


def get_bool(key: str, default: bool = False, uow: UnitOfWork | None = None) -> bool:
    value = _load(uow).get(key)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "sim", "yes")
