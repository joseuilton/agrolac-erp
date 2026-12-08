"""Small option lists for selectboxes (read-only, cached for a few seconds).

Every function returns ``list[dict]`` with at least ``id`` and ``name``.
Call ``invalidate()`` after writing master data so selects refresh immediately.
"""

from __future__ import annotations

import logging
import time
from typing import Callable

from sqlalchemy.exc import OperationalError

from app.core.auth import require_user
from app.core.db import read

log = logging.getLogger("agrolac")

_CACHE: dict[tuple, tuple[float, list[dict]]] = {}
_TTL = 30.0


def invalidate() -> None:
    _CACHE.clear()


def _cached(key: tuple, loader: Callable[[], list[dict]]) -> list[dict]:
    require_user()
    hit = _CACHE.get(key)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    try:
        data = loader()
    except (OperationalError, RuntimeError):  # unreachable or not configured
        # Database unreachable: option lists degrade to empty; the page's main
        # load (safe_load) shows the friendly connection message.
        log.exception("lookup %s failed (database unavailable)", key[0])
        return []
    _CACHE[key] = (time.monotonic(), data)
    return data


def _q(sql: str, **params) -> list[dict]:
    with read() as uow:
        return uow.all(sql, **params)


def routes(type_: str | None = None) -> list[dict]:
    return _cached(("routes", type_), lambda: _q(
        "select id, name, type from route where active and (cast(:t as text) is null or type = :t) order by name",
        t=type_))


def customers(type_: str | None = None, include_walk_in: bool = False) -> list[dict]:
    return _cached(("customers", type_, include_walk_in), lambda: _q(
        """select id, name, type, city, route_id, credit_limit, payment_term_days from customer
           where active and (cast(:t as text) is null or type = :t) and (:w or id <> 1)
           order by id = 1 desc, name""", t=type_, w=include_walk_in))


def suppliers(types: tuple[str, ...] | None = None) -> list[dict]:
    return _cached(("suppliers", types), lambda: _q(
        """select id, name, type, city, base_price_per_liter, route_id, payment_term_days from supplier
           where active and (cast(:t as text[]) is null or type = any(cast(:t as text[]))) order by name""",
        t=list(types) if types else None))


def products(categories: tuple[str, ...] | None = None) -> list[dict]:
    return _cached(("products", categories), lambda: _q(
        """select id, code, name, category, unit, tracks_batch, shelf_life_days, wholesale_price, retail_price,
                  unit_weight_kg, average_cost, min_stock
           from product
           where active and (cast(:c as text[]) is null or category = any(cast(:c as text[])))
           order by name""", c=list(categories) if categories else None))


def animals(status: str | None = None) -> list[dict]:
    return _cached(("animals", status), lambda: _q(
        """select id, tag, name, status, tag || coalesce(' · ' || name, '') as label from animal
           where active and (cast(:s as text) is null or status = :s) order by tag""", s=status))


def vehicles(usage: str | None = None) -> list[dict]:
    """``usage`` = 'collection' or 'delivery' also returns 'mixed' vehicles."""
    return _cached(("vehicles", usage), lambda: _q(
        """select id, plate, description, usage_type, capacity_liters, capacity_kg,
                  plate || ' · ' || description as name
           from vehicle where active and (cast(:u as text) is null or usage_type in (:u, 'mixed'))
           order by plate""", u=usage))


def drivers() -> list[dict]:
    return _cached(("drivers",), lambda: _q("select id, name from driver where active order by name"))


def financial_accounts() -> list[dict]:
    return _cached(("accounts",), lambda: _q(
        """select fa.id, fa.name, fa.type, b.balance from financial_account fa
           join v_financial_account_balance b on b.financial_account_id = fa.id
           where fa.active order by fa.type, fa.name"""))


def financial_categories(type_: str | None = None) -> list[dict]:
    return _cached(("categories", type_), lambda: _q(
        """select id, code, name, type, group_name from financial_category
           where active and (cast(:t as text) is null or type = :t) order by name""", t=type_))


def by_id(items: list[dict]) -> dict[int, dict]:
    return {i["id"]: i for i in items}
