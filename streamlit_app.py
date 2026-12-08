"""AgroLac ERP — entry point.

Configures the page, theme, Google login (st.login), and role-based navigation.
Run locally with:  streamlit run streamlit_app.py
"""

from __future__ import annotations

import logging
import os

import streamlit as st

from app.core import settings
from app.core.labels import label
from app.navigation import pages_for
from app.services import auth_service
from app.ui.components import show_flash
from app.ui.theme import apply_theme

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

st.set_page_config(
    page_title="AgroLac ERP",
    page_icon=":material/water_drop:",
    layout="wide",
    initial_sidebar_state="expanded",
)
apply_theme()


def _secret(section: str, key: str, default=None):
    try:
        return st.secrets.get(section, {}).get(key, default)
    except Exception:
        return default


def _dev_email() -> str | None:
    """Local development login (no Google). Never enable it in production."""
    return os.environ.get("AGROLAC_DEV_EMAIL") or _secret("dev", "login_email")


def _google_logged_in() -> bool:
    """st.user has no 'is_logged_in' when [auth] is not configured."""
    try:
        return bool(st.user.get("is_logged_in", False))
    except Exception:
        return False


def _google_configured() -> bool:
    try:
        return "auth" in st.secrets
    except Exception:
        return False


def login_screen() -> None:
    _, center, _ = st.columns([1, 1.3, 1])
    with center:
        st.markdown("<div style='height:8vh'></div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(
                "<div style='text-align:center'>"
                "<div style='font-family:Material Symbols Rounded;font-size:54px;color:#2E6B3F'>water_drop</div>"
                "<p class='al-title' style='font-size:34px'>AgroLac ERP</p>"
                "<p class='al-sub'>Gestão do curral ao balcão</p></div>",
                unsafe_allow_html=True,
            )
            st.write("")
            if _google_configured():
                if st.button("Entrar com Google", type="primary", icon=":material/login:", width="stretch"):
                    st.login("google")
            dev = _dev_email()
            if dev:
                st.caption("Modo de desenvolvimento ativo")
                if st.button(f"Entrar como {dev}", width="stretch", icon=":material/code:"):
                    st.session_state["_dev_login"] = dev
                    st.rerun()
            if not _google_configured() and not dev:
                st.error(
                    "Login não configurado. Preencha a seção [auth] em .streamlit/secrets.toml "
                    "(veja o README)."
                )
            st.caption("Acesso restrito a usuários liberados pelo administrador.")


def denied_screen(email: str) -> None:
    _, center, _ = st.columns([1, 1.3, 1])
    with center:
        st.markdown("<div style='height:8vh'></div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown("### Acesso não autorizado")
            st.write(f"O e-mail **{email}** não está liberado no AgroLac ERP.")
            st.write("Peça ao administrador para cadastrar seu e-mail em **Administração › Usuários**.")
            if st.button("Usar outra conta", type="primary", width="stretch"):
                st.session_state.clear()
                if _google_logged_in():
                    st.logout()
                st.rerun()


def resolve_user():
    """Return the CurrentUser for this session (or render login/denied and stop)."""
    if "user" in st.session_state and st.session_state["user"] is not None:
        return st.session_state["user"]

    email, name = None, None
    if st.session_state.get("_dev_login"):
        email, name = st.session_state["_dev_login"], "Usuário de teste"
    elif _google_logged_in():
        email, name = st.user.get("email"), st.user.get("name")

    if not email:
        login_screen()
        st.stop()

    try:
        user = auth_service.authenticate(email, name)
    except Exception:  # noqa: BLE001
        logging.exception("Authentication failed")
        st.error("Não foi possível conectar ao banco de dados. Verifique a configuração [database] em secrets.")
        st.stop()
    if user is None:
        denied_screen(email)
        st.stop()
    st.session_state["user"] = user
    return user


def sidebar(user) -> None:
    with st.sidebar:
        try:
            company = settings.get_text("company.name", "Laticínio")
            city = settings.get_text("company.city", "Venturosa/PE")
        except Exception:
            company, city = "Laticínio", "Venturosa/PE"
        st.markdown(
            f"<p class='al-brand'>AgroLac ERP</p><p class='al-brand-sub'>{company} · {city}</p>",
            unsafe_allow_html=True,
        )


def sidebar_footer(user) -> None:
    with st.sidebar:
        st.divider()
        st.markdown(f"**{user.name}**  \n<span class='al-muted'>{label('user.role', user.role)} · {user.email}</span>",
                    unsafe_allow_html=True)
        if st.button("Sair", icon=":material/logout:", width="stretch"):
            dev = st.session_state.get("_dev_login")
            st.session_state.clear()
            if not dev and _google_logged_in():
                st.logout()
            st.rerun()


def build_navigation(user):
    sections: dict[str, list] = {}
    for p in pages_for(user.role):
        # Relative to this script, so st.page_link("app/pages/<file>.py") resolves to the same page.
        page = st.Page(
            f"app/pages/{p.file}",
            title=p.title,
            icon=p.icon,
            url_path=p.url,
            default=p.default,
        )
        sections.setdefault(p.section, []).append(page)
    return st.navigation(sections, position="sidebar", expanded=True)


user = resolve_user()
sidebar(user)
nav = build_navigation(user)
sidebar_footer(user)
show_flash()
nav.run()
