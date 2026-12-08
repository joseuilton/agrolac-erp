"""T92 · Auditoria — timeline of every write operation (RN37)."""

from __future__ import annotations

import html
import json

import streamlit as st

from app.core import fmt
from app.core.labels import label, labeler, options
from app.services import admin_service
from app.ui.components import empty_state, kpi_row, page_header, period_filter, safe_load, status_badge

ENTITY_LABELS = {
    "app_user": "Usuário", "customer": "Cliente", "supplier": "Fornecedor", "product": "Produto",
    "recipe": "Ficha técnica", "animal": "Animal", "vehicle": "Veículo", "driver": "Motorista",
    "route": "Rota", "financial_category": "Categoria financeira", "financial_account": "Conta financeira",
    "setting": "Parâmetro", "milking": "Ordenha", "milk_receipt": "Entrada de leite", "purchase": "Compra",
    "producer_settlement": "Fechamento de produtor", "production_order": "Ordem de produção", "batch": "Lote",
    "stock_movement": "Movimentação de estoque", "sale": "Venda", "sale_return": "Devolução", "trip": "Viagem",
    "account_payable": "Conta a pagar", "account_receivable": "Conta a receber",
    "financial_entry": "Lançamento financeiro",
}

page_header("Auditoria", "Quem fez o quê e quando: toda gravação fica registrada", "admin")

c1, c2, c3, c4 = st.columns([2, 2, 2, 2])
with c1:
    start, end = period_filter("audit_period", default_days=7)
users = safe_load(admin_service.audit_users, default=[])
user_ids = [None] + [u["id"] for u in users]
user_names = {u["id"]: u["name"] for u in users}
user_id = c2.selectbox("Usuário", user_ids, format_func=lambda i: "Todos" if i is None else user_names[i])
entities = safe_load(admin_service.audit_entities, default=[])
entity = c3.selectbox("Entidade", [None] + entities,
                      format_func=lambda e: "Todas" if e is None else ENTITY_LABELS.get(e, e))
action = c4.selectbox("Ação", [None] + options("audit.action"),
                      format_func=lambda a: "Todas" if a is None else labeler("audit.action")(a))

rows = safe_load(admin_service.list_audit, start, end, user_id, entity, action, 500, default=[])

kpi_row([
    {"label": "Registros", "value": str(len(rows)), "foot": "máximo de 500 por consulta"},
    {"label": "Usuários distintos", "value": str(len({r['user_id'] for r in rows if r['user_id']}))},
    {"label": "Cancelamentos/estornos", "value": str(sum(1 for r in rows if r["action"] in ("cancel", "reverse"))),
     "tone": "warning" if any(r["action"] in ("cancel", "reverse") for r in rows) else None},
])
st.write("")

if not rows:
    empty_state("Nenhum registro de auditoria neste período.", "history")
    st.stop()

current_day = None
for r in rows:
    day = fmt.date_br(r["occurred_at"])
    if day != current_day:
        current_day = day
        st.markdown(f"##### {day} · {fmt.relative_date(r['occurred_at'])}")
    who = r["user_name"] or "Sistema / não identificado"
    what = ENTITY_LABELS.get(r["entity"], r["entity"])
    ref = f" #{r['entity_id']}" if r["entity_id"] else ""
    when = fmt.datetime_br(r["occurred_at"])[-5:]
    line = (f"<span class='al-muted'>{when}</span> &nbsp; {status_badge('audit.action', r['action'])} "
            f"&nbsp; <b>{html.escape(what)}{ref}</b> &nbsp;·&nbsp; {html.escape(who)}")
    if r["details"]:
        with st.expander(f"{when} · {label('audit.action', r['action'])} · {what}{ref} · {who}"):
            st.markdown(line, unsafe_allow_html=True)
            details = r["details"] if isinstance(r["details"], (dict, list)) else json.loads(r["details"])
            st.json(details, expanded=True)
    else:
        st.markdown(line, unsafe_allow_html=True)
