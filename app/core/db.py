"""Database access: engine, unit of work and small query helpers.

Every write endpoint runs inside exactly one ``UnitOfWork`` (one transaction).
Any exception rolls everything back, so a sale can never be invoiced without
its stock and financial effects (convention C3).

SQL notes for this project:
* use named binds (``:name``) and pass values as keyword arguments;
* for "IN" lists use ``= any(:ids)`` and pass a Python list;
* never write ``:param::type`` (it confuses the bind parser), use ``cast(:param as type)``.
"""

from __future__ import annotations

import os
import threading
from typing import Any, Iterable

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine

from app.core.errors import NotFound

_engine: Engine | None = None
_engine_lock = threading.Lock()


def database_url() -> str:
    """Read the connection URL from the environment or from Streamlit secrets."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        try:
            import streamlit as st

            url = st.secrets["database"]["url"]
        except Exception as exc:  # pragma: no cover - configuration error
            raise RuntimeError(
                "Configure a conexão com o banco em .streamlit/secrets.toml ([database] url) "
                "ou na variável de ambiente DATABASE_URL."
            ) from exc
    if url.startswith("postgresql://") or url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    return url


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                engine = create_engine(
                    database_url(),
                    pool_size=5,
                    max_overflow=5,
                    pool_pre_ping=True,
                    pool_recycle=1800,
                )

                @event.listens_for(engine, "connect")
                def _set_timezone(dbapi_conn, _record):  # noqa: ANN001
                    # current_date / now() must follow Pernambuco's local time.
                    with dbapi_conn.cursor() as cur:
                        cur.execute("set time zone 'America/Recife'")
                    dbapi_conn.commit()

                _engine = engine
    return _engine


class UnitOfWork:
    """One database transaction. Commit on success, rollback on any exception."""

    def __init__(self, read_only: bool = False):
        self.read_only = read_only
        self.conn: Connection | None = None

    def __enter__(self) -> "UnitOfWork":
        self.conn = get_engine().connect()
        self._tx = self.conn.begin()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            if exc_type is not None or self.read_only:
                self._tx.rollback()
            else:
                self._tx.commit()
        finally:
            self.conn.close()
        return False

    # ------------------------------------------------------------------ queries
    def all(self, sql: str, **params: Any) -> list[dict]:
        result = self.conn.execute(text(sql), params)
        return [dict(row._mapping) for row in result]

    def one(self, sql: str, **params: Any) -> dict | None:
        row = self.conn.execute(text(sql), params).first()
        return dict(row._mapping) if row is not None else None

    def one_or_404(self, sql: str, message: str = "Registro não encontrado.", **params: Any) -> dict:
        row = self.one(sql, **params)
        if row is None:
            raise NotFound(message)
        return row

    def scalar(self, sql: str, **params: Any) -> Any:
        return self.conn.execute(text(sql), params).scalar()

    def execute(self, sql: str, **params: Any) -> int:
        return self.conn.execute(text(sql), params).rowcount

    # ------------------------------------------------------------------ helpers
    def insert(self, table: str, data: dict[str, Any], returning: str = "id") -> Any:
        cols = list(data.keys())
        sql = (
            f"insert into {table} ({', '.join(cols)}) "
            f"values ({', '.join(':' + c for c in cols)}) returning {returning}"
        )
        return self.scalar(sql, **data)

    def update(self, table: str, row_id: int, data: dict[str, Any]) -> int:
        if not data:
            return 0
        sets = ", ".join(f"{c} = :{c}" for c in data)
        return self.execute(f"update {table} set {sets} where id = :_id", _id=row_id, **data)

    def next_number(self, prefix: str) -> str:
        """Document number such as PV-2026-000123 (unique per prefix and year)."""
        return self.scalar("select next_document_number(:p)", p=prefix)


def read() -> UnitOfWork:
    """Read-only unit of work (always rolled back)."""
    return UnitOfWork(read_only=True)


def lock_rows(uow: UnitOfWork, table: str, ids: Iterable[int]) -> None:
    """Lock rows ``FOR UPDATE`` always in id order (avoids deadlocks, convention C4)."""
    ids = sorted({int(i) for i in ids if i is not None})
    if ids:
        uow.all(f"select id from {table} where id = any(:ids) order by id for update", ids=ids)
