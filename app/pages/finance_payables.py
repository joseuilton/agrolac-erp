"""T70 · Contas a pagar."""

from __future__ import annotations

import streamlit as st

from app.ui.components import page_header
from app.ui.finance_widgets import PAYABLE, manual_dialog, summary_cards, titles_section


def header_actions():
    if st.button("Nova conta a pagar", type="primary", icon=":material/add:", width="stretch"):
        manual_dialog(PAYABLE)


page_header("Contas a pagar", "Produtores, fornecedores, fretes e despesas da fábrica", "finance", header_actions)
summary_cards(PAYABLE)
st.write("")
titles_section(PAYABLE)
