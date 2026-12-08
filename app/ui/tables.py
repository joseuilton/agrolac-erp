"""Standard data tables: pt-BR formatting, status colors and single-row selection.

Example:
    selected = data_table(
        rows,
        {
            "number": col_text("Nº"),
            "customer": col_text("Cliente"),
            "total": col_money("Total"),
            "status": col_status("Status", "sale.status"),
        },
        key="sales_table",
    )
    if selected: ...  # dict with the ORIGINAL row values (ids, raw numbers)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import pandas as pd
import streamlit as st

from app.core import fmt
from app.core.labels import label, tone
from app.ui.theme import TONES


@dataclass
class Col:
    title: str
    kind: str = "text"            # text | money | qty | number | date | datetime | status | pct | bool | relative
    domain: str | None = None     # for status
    unit_field: str | None = None  # for qty: row key holding the unit
    unit: str | None = None       # for qty: fixed unit
    decimals: int = 2
    formatter: Callable[[dict], str] | None = None
    width: str | None = None      # small | medium | large


def col_text(title: str, width: str | None = None) -> Col:
    return Col(title, "text", width=width)


def col_money(title: str) -> Col:
    return Col(title, "money")


def col_qty(title: str, unit_field: str | None = "unit", unit: str | None = None) -> Col:
    return Col(title, "qty", unit_field=unit_field, unit=unit)


def col_number(title: str, decimals: int = 2) -> Col:
    return Col(title, "number", decimals=decimals)


def col_pct(title: str, decimals: int = 1) -> Col:
    return Col(title, "pct", decimals=decimals)


def col_date(title: str) -> Col:
    return Col(title, "date")


def col_datetime(title: str) -> Col:
    return Col(title, "datetime")


def col_relative(title: str) -> Col:
    return Col(title, "relative")


def col_status(title: str, domain: str) -> Col:
    return Col(title, "status", domain=domain)


def col_bool(title: str) -> Col:
    return Col(title, "bool")


def col_custom(title: str, formatter: Callable[[dict], str]) -> Col:
    return Col(title, "custom", formatter=formatter)


def _format(row: dict, key: str, col: Col) -> Any:
    value = row.get(key)
    if col.kind == "custom" and col.formatter:
        return col.formatter(row)
    if col.kind == "money":
        return fmt.brl(value)
    if col.kind == "qty":
        unit = col.unit or (row.get(col.unit_field) if col.unit_field else None)
        return fmt.qty(value, unit)
    if col.kind == "number":
        return fmt.num(value, col.decimals)
    if col.kind == "pct":
        return fmt.pct(value, col.decimals)
    if col.kind == "date":
        return fmt.date_br(value)
    if col.kind == "datetime":
        return fmt.datetime_br(value)
    if col.kind == "relative":
        return fmt.relative_date(value)
    if col.kind == "status":
        return label(col.domain or "", value)
    if col.kind == "bool":
        return "Sim" if value else "Não"
    return "" if value is None else str(value)


def data_table(
    rows: list[dict],
    columns: dict[str, Col],
    key: str,
    selectable: bool = True,
    height: int | str = "auto",
    hide_index: bool = True,
) -> dict | None:
    """Render a formatted table. Returns the selected ORIGINAL row (or None)."""
    if not rows:
        return None
    display = pd.DataFrame(
        [{col.title: _format(r, k, col) for k, col in columns.items()} for r in rows]
    )

    status_cols = {col.title: (k, col.domain) for k, col in columns.items() if col.kind == "status"}
    right_cols = [c.title for c in columns.values() if c.kind in ("money", "qty", "number", "pct")]

    styler = display.style
    if right_cols:
        styler = styler.set_properties(subset=right_cols, **{"text-align": "right"})
    for title, (k, domain) in status_cols.items():
        tones = [tone(domain or "", r.get(k)) for r in rows]

        def _style(series, tones=tones):
            out = []
            for t in tones:
                fg, bg = TONES.get(t, TONES["neutral"])
                out.append(f"color:{fg};background-color:{bg};font-weight:600")
            return out

        styler = styler.apply(_style, subset=[title])

    column_config = {
        c.title: st.column_config.Column(width=c.width) for c in columns.values() if c.width
    }
    if selectable:
        event = st.dataframe(
            styler,
            key=key,
            hide_index=hide_index,
            width="stretch",
            on_select="rerun",
            selection_mode="single-row",
            height=height,
            column_config=column_config or None,
        )
        selected = event.selection.rows if event and event.selection else []
        if selected:
            return rows[selected[0]]
        return None
    st.dataframe(styler, key=key, hide_index=hide_index, width="stretch", height=height,
                 column_config=column_config or None)
    return None


def to_csv(rows: list[dict], columns: dict[str, Col]) -> bytes:
    df = pd.DataFrame([{col.title: _format(r, k, col) for k, col in columns.items()} for r in rows])
    return df.to_csv(index=False, sep=";").encode("utf-8-sig")
