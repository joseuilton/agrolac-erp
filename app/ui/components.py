"""Reusable UI components (docs/04 §B6). All user-facing text in Portuguese."""

from __future__ import annotations

import html
import logging
from datetime import date, timedelta
from typing import Any, Callable

import streamlit as st

from app.core import fmt
from app.core.errors import AppError, BusinessRuleError, NotFound, PermissionDenied, ValidationError
from app.core.labels import label, tone
from app.ui.theme import MODULES, TONES

log = logging.getLogger("agrolac")


# --------------------------------------------------------------------------- header
def page_header(title: str, subtitle: str = "", module: str = "home", actions: Callable | None = None) -> None:
    color, icon = MODULES.get(module, MODULES["home"])
    icon_name = icon.replace(":material/", "").rstrip(":")
    left, right = st.columns([5, 2], vertical_alignment="center")
    with left:
        st.markdown(
            f"""<div class="al-header">
                  <div class="al-header-icon" style="background:{color}"><span>{icon_name}</span></div>
                  <div><p class="al-title">{html.escape(title)}</p>
                  {'<p class="al-sub">' + html.escape(subtitle) + '</p>' if subtitle else ''}</div>
                </div>""",
            unsafe_allow_html=True,
        )
    if actions:
        with right:
            actions()


# --------------------------------------------------------------------------- KPI
def kpi_card(label_: str, value: str, foot: str = "", tone_: str | None = None, delta: float | None = None) -> None:
    delta_html = ""
    if delta is not None:
        cls = "al-up" if delta >= 0 else "al-down"
        arrow = "▲" if delta >= 0 else "▼"
        delta_html = f'<span class="{cls}">{arrow} {fmt.num(abs(delta), 1)}%</span> '
    st.markdown(
        f"""<div class="al-kpi {('tone-' + tone_) if tone_ else ''}">
              <div class="al-kpi-label">{html.escape(label_)}</div>
              <div class="al-kpi-value">{html.escape(value)}</div>
              <div class="al-kpi-foot">{delta_html}{html.escape(foot)}</div>
            </div>""",
        unsafe_allow_html=True,
    )


def kpi_row(items: list[dict]) -> None:
    """items: [{label, value, foot?, tone?, delta?}]"""
    cols = st.columns(len(items))
    for col, item in zip(cols, items):
        with col:
            kpi_card(item["label"], item["value"], item.get("foot", ""), item.get("tone"), item.get("delta"))


# --------------------------------------------------------------------------- badges
def badge_html(text: str, tone_: str = "neutral") -> str:
    fg, bg = TONES.get(tone_, TONES["neutral"])
    return f'<span class="al-badge" style="color:{fg};background:{bg}">{html.escape(text)}</span>'


def status_badge(domain: str, value: str | None) -> str:
    return badge_html(label(domain, value), tone(domain, value))


def badges(*parts: str) -> None:
    st.markdown(" ".join(parts), unsafe_allow_html=True)


# --------------------------------------------------------------------------- feedback
def flash(message: str, icon: str = "✅") -> None:
    """Message shown as a toast on the next run (survives st.rerun)."""
    st.session_state.setdefault("_flash", []).append((message, icon))


def show_flash() -> None:
    for message, icon in st.session_state.pop("_flash", []):
        st.toast(message, icon=icon)


def run(fn: Callable, *args: Any, success: str | Callable[[Any], str] | None = None,
        rerun: bool = True, **kwargs: Any) -> tuple[bool, Any]:
    """Call a service endpoint showing friendly errors (docs/04 §A6).

    Returns ``(ok, result)``. On success shows ``success`` as a toast and reruns the page
    (unless ``rerun=False``).
    """
    try:
        result = fn(*args, **kwargs)
    except ValidationError as exc:
        st.error(exc.message, icon=":material/edit_note:")
        return False, None
    except BusinessRuleError as exc:
        st.error(exc.message, icon=":material/gpp_maybe:")
        st.caption(f"Regra de negócio {exc.rule}")
        return False, None
    except PermissionDenied as exc:
        st.warning(exc.message, icon=":material/lock:")
        return False, None
    except NotFound as exc:
        st.info(exc.message)
        return False, None
    except AppError as exc:
        st.error(exc.message)
        return False, None
    except Exception:  # noqa: BLE001
        log.exception("Unexpected error in %s", getattr(fn, "__name__", fn))
        st.error("Algo deu errado. Nada foi gravado. Tente novamente ou fale com o administrador.")
        return False, None
    if success:
        flash(success(result) if callable(success) else success)
    if rerun:
        st.rerun()
    return True, result


def safe_load(fn: Callable, *args: Any, default: Any = None, **kwargs: Any) -> Any:
    """Call a read endpoint; show the error and return ``default`` on failure."""
    try:
        return fn(*args, **kwargs)
    except AppError as exc:
        st.warning(exc.message)
    except Exception:  # noqa: BLE001
        log.exception("Load error in %s", getattr(fn, "__name__", fn))
        st.error("Não foi possível carregar os dados. Verifique a conexão com o banco.")
    return default


# --------------------------------------------------------------------------- misc
def empty_state(text: str, icon: str = "inbox") -> None:
    st.markdown(
        f'<div class="al-empty"><div class="ico">{icon}</div><div>{html.escape(text)}</div></div>',
        unsafe_allow_html=True,
    )


def alert_row(level: str, text: str) -> None:
    fg, bg = TONES.get(level, TONES["neutral"])
    dot = {"danger": "●", "warning": "●", "info": "●", "success": "●"}.get(level, "●")
    st.markdown(
        f'<div class="al-alert" style="background:{bg};color:{fg}"><b>{dot}</b>'
        f'<span style="color:#2B2A26">{html.escape(text)}</span></div>',
        unsafe_allow_html=True,
    )


def capacity_bar(used: float, total: float | None, unit: str = "") -> None:
    if not total:
        st.caption(f"Carga: {fmt.num(used, 1)} {unit} (capacidade não informada)")
        return
    ratio = used / total if total else 0
    color = "#2E7D32" if ratio < 0.8 else ("#E8B23A" if ratio <= 1 else "#B3261E")
    st.markdown(
        f'<div class="al-muted">Capacidade: <b>{fmt.num(used, 1)} / {fmt.num(total, 1)} {unit}</b> '
        f'({fmt.num(ratio * 100, 0)}%)</div>'
        f'<div class="al-bar"><div style="width:{min(ratio, 1) * 100:.1f}%;background:{color}"></div></div>',
        unsafe_allow_html=True,
    )


def stepper(steps: list[str], current_index: int) -> None:
    parts = []
    for i, s in enumerate(steps):
        cls = "done" if i < current_index else ("now" if i == current_index else "")
        parts.append(f'<span class="al-step {cls}">{html.escape(s)}</span>')
    st.markdown('<div class="al-steps">' + " › ".join(parts) + "</div>", unsafe_allow_html=True)


def period_filter(key: str, default_days: int = 30, label_: str = "Período") -> tuple[date, date]:
    """Date range input with sensible default (last N days)."""
    end = fmt.today()
    start = end - timedelta(days=default_days)
    value = st.date_input(label_, value=(start, end), format="DD/MM/YYYY", key=key)
    if isinstance(value, (tuple, list)):
        if len(value) == 2:
            return value[0], value[1]
        if len(value) == 1:
            return value[0], value[0]
    return start, end


def confirm_dialog(title: str, impacts: list[str], on_confirm: Callable[[str], Any], *,
                   success: str, require_reason: bool = True, button: str = "Confirmar",
                   danger: bool = True) -> None:
    """Open a modal confirmation (docs/03 §3.3). ``on_confirm`` receives the reason text."""

    @st.dialog(title)
    def _dialog():
        if impacts:
            st.markdown("**Esta ação vai:**")
            for item in impacts:
                st.markdown(f"- {item}")
        reason = ""
        if require_reason:
            reason = st.text_area("Motivo *", key=f"reason_{title}", placeholder="Descreva o motivo")
        c1, c2 = st.columns(2)
        if c1.button("Voltar", width="stretch"):
            st.rerun()
        if c2.button(button, type="primary", width="stretch", disabled=require_reason and not reason.strip()):
            run(on_confirm, reason.strip(), success=success)
        if danger:
            st.caption("Ação registrada na auditoria.")

    _dialog()


def detail_grid(items: list[tuple[str, str]], columns: int = 3) -> None:
    """Small label/value grid for detail panels."""
    cols = st.columns(columns)
    for i, (k, v) in enumerate(items):
        with cols[i % columns]:
            st.markdown(f'<div class="al-muted">{html.escape(k)}</div><div style="font-weight:600">{v}</div>',
                        unsafe_allow_html=True)


def page_link(path: str, label_: str, icon: str | None = None, container=None, **kwargs) -> None:
    """``st.page_link`` that degrades to plain text when the page is not registered
    (e.g. the current role has no access to it, or the page is rendered standalone)."""
    from streamlit.errors import StreamlitPageNotFoundError

    target = container or st
    try:
        target.page_link(path, label=label_, icon=icon, **kwargs)
    except StreamlitPageNotFoundError:
        target.markdown(f'<span class="al-muted">{html.escape(label_)}</span>', unsafe_allow_html=True)
