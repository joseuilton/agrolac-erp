"""Shared UI for the payables (T70) and receivables (T71) screens — mirrored layouts."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import streamlit as st

from app.core import fmt
from app.core.auth import has_role
from app.services import finance_service, lookup_service
from app.ui.components import (badge_html, badges, confirm_dialog, detail_grid, empty_state, kpi_row,
                               period_filter, run, safe_load, status_badge)
from app.ui.tables import (col_custom, col_date, col_money, col_status, col_text, data_table)


@dataclass(frozen=True)
class Kind:
    key: str               # payable | receivable
    party_field: str       # supplier | customer
    party_id_field: str    # supplier_id | customer_id
    party_label: str       # Fornecedor | Cliente
    settled_word: str      # Pago | Recebido
    settle_verb: str       # Pagar | Receber
    settled_status: str    # paid | received
    category_type: str     # expense | income
    source_domain: str     # account_payable.source | account_receivable.source


PAYABLE = Kind("payable", "supplier", "supplier_id", "Fornecedor", "Pago", "Pagar", "paid", "expense",
               "account_payable.source")
RECEIVABLE = Kind("receivable", "customer", "customer_id", "Cliente", "Recebido", "Receber", "received",
                  "income", "account_receivable.source")

SITUATIONS = ["open", "overdue", "settled", "canceled", "all"]


def _situation_label(kind: Kind, value: str) -> str:
    return {"open": "Abertas", "overdue": "Vencidas", "settled": "Pagas" if kind.key == "payable" else "Recebidas",
            "canceled": "Canceladas", "all": "Todas"}[value]


def _accounts() -> list[dict]:
    return safe_load(lookup_service.financial_accounts, default=[]) or []


def _account_label(accounts: list[dict]):
    by_id = {a["id"]: a for a in accounts}
    return lambda i: f"{by_id[i]['name']} · saldo {fmt.brl(by_id[i]['balance'])}"


def summary_cards(kind: Kind) -> None:
    fn = finance_service.summary_payables if kind.key == "payable" else finance_service.summary_receivables
    s = safe_load(fn)
    if not s:
        return
    kpi_row([
        {"label": "Vencido", "value": fmt.brl(s["overdue_amount"]), "foot": f"{s['overdue_count']} título(s)",
         "tone": "danger" if s["overdue_count"] else None},
        {"label": "Vence hoje", "value": fmt.brl(s["due_today_amount"]), "foot": f"{s['due_today_count']} título(s)",
         "tone": "warning" if s["due_today_count"] else None},
        {"label": "Próximos 7 dias", "value": fmt.brl(s["next7_amount"]), "foot": f"{s['next7_count']} título(s)"},
        {"label": f"{kind.settled_word} no mês", "value": fmt.brl(s["settled_month_amount"]),
         "foot": f"em aberto: {fmt.brl(s['open_amount'])}", "tone": "success"},
    ])


def filters(kind: Kind) -> dict:
    situation = st.pills("Situação", SITUATIONS, default="open", key=f"{kind.key}_situation",
                         format_func=lambda v: _situation_label(kind, v), label_visibility="collapsed") or "all"
    c1, c2, c3, c4 = st.columns([2.2, 2, 1.8, 1.6])
    search = c1.text_input("Buscar", placeholder=f"Descrição ou {kind.party_label.lower()}",
                           key=f"{kind.key}_search", label_visibility="collapsed")
    if kind.key == "payable":
        parties = safe_load(lookup_service.suppliers, default=[]) or []
    else:
        parties = safe_load(lookup_service.customers, None, True, default=[]) or []
    party_names = {p["id"]: p["name"] for p in parties}
    party = c2.selectbox(kind.party_label, [None] + list(party_names), key=f"{kind.key}_party",
                         label_visibility="collapsed",
                         format_func=lambda i: f"Todos os {kind.party_label.lower()}s" if i is None else party_names[i])
    cats = safe_load(lookup_service.financial_categories, kind.category_type, default=[]) or []
    cat_names = {c["id"]: c["name"] for c in cats}
    category = c3.selectbox("Categoria", [None] + list(cat_names), key=f"{kind.key}_cat",
                            label_visibility="collapsed",
                            format_func=lambda i: "Todas as categorias" if i is None else cat_names[i])
    use_period = c4.toggle("Filtrar vencimento", key=f"{kind.key}_use_period")
    start = end = None
    if use_period:
        start, end = period_filter(f"{kind.key}_period", default_days=30, label_="Vencimento entre")
    return dict(situation=situation, due_start=start, due_end=end, party=party, category_id=category,
                search=search or None)


def titles_table(kind: Kind, rows: list[dict], key: str) -> dict | None:
    return data_table(
        rows,
        {
            "due_date": col_date("Vencimento"),
            "description": col_text("Descrição", "large"),
            kind.party_field: col_text(kind.party_label),
            "category": col_text("Categoria"),
            "source": col_status("Origem", kind.source_domain),
            "installment": col_custom("Parcela", lambda r: f"{r['installment']}/{r['total_installments']}"),
            "net_amount": col_money("Valor"),
            "situation": col_status("Situação", "account.situation"),
            "days_overdue": col_custom("Atraso", lambda r: f"{r['days_overdue']} d" if r["days_overdue"] else ""),
        },
        key=key,
    )


def settle_dialog(kind: Kind, title: dict) -> None:
    @st.dialog(f"{kind.settle_verb} conta", width="medium")
    def _dlg():
        base = Decimal(title["net_amount"])
        st.markdown(f"**{title['description']}**")
        st.caption(f"{kind.party_label}: {title.get(kind.party_field) or '—'} · vencimento "
                   f"{fmt.date_br(title['due_date'])} · valor {fmt.brl(base)}")
        accounts = _accounts()
        if not accounts:
            st.error("Cadastre uma conta financeira em Cadastros › Plano financeiro.")
            return
        on_date = st.date_input("Data *", value=fmt.today(), max_value=fmt.today(), format="DD/MM/YYYY")
        account_id = st.selectbox("Conta financeira *", [a["id"] for a in accounts],
                                  format_func=_account_label(accounts))
        c1, c2 = st.columns(2)
        interest = c1.number_input("Juros (R$)", min_value=0.0, step=1.0, value=0.0)
        discount = c2.number_input("Desconto (R$)", min_value=0.0, step=1.0, value=0.0)
        final = base + Decimal(str(interest)) - Decimal(str(discount))
        st.markdown(f"### Valor final: {fmt.brl(final)}")
        if st.button(f"Confirmar — {kind.settle_verb.lower()} {fmt.brl(final)}", type="primary", width="stretch"):
            fn = finance_service.pay if kind.key == "payable" else finance_service.receive
            run(fn, title["id"], on_date, account_id, interest, discount,
                success=f"Baixa registrada: {fmt.brl(final)}.")

    _dlg()


def manual_dialog(kind: Kind) -> None:
    @st.dialog("Nova conta a pagar" if kind.key == "payable" else "Nova conta a receber", width="large")
    def _dlg():
        cats = safe_load(lookup_service.financial_categories, kind.category_type, default=[]) or []
        if kind.key == "payable":
            parties = safe_load(lookup_service.suppliers, default=[]) or []
        else:
            parties = safe_load(lookup_service.customers, None, True, default=[]) or []
        party_names = {p["id"]: p["name"] for p in parties}
        cat_names = {c["id"]: c["name"] for c in cats}
        with st.form(f"manual_{kind.key}", border=False):
            description = st.text_input("Descrição *", placeholder="Ex.: Conta de energia de novembro"
                                        if kind.key == "payable" else "Ex.: Venda de bezerro")
            c1, c2 = st.columns(2)
            party_opts = ([None] if kind.key == "payable" else []) + list(party_names)
            party = c1.selectbox(f"{kind.party_label}{'' if kind.key == 'payable' else ' *'}", party_opts,
                                 format_func=lambda i: "— nenhum —" if i is None else party_names[i])
            category = c2.selectbox("Categoria *", list(cat_names), format_func=lambda i: cat_names[i])
            c1, c2, c3 = st.columns(3)
            amount = c1.number_input("Valor total (R$) *", min_value=0.0, step=10.0)
            installments = c2.number_input("Parcelas", min_value=1, max_value=24, value=1)
            interval = c3.number_input("Intervalo (dias)", min_value=1, max_value=365, value=30)
            c1, c2 = st.columns(2)
            issue = c1.date_input("Emissão *", value=fmt.today(), format="DD/MM/YYYY")
            first_due = c2.date_input("1º vencimento *", value=fmt.today(), format="DD/MM/YYYY")
            ok = st.form_submit_button("Salvar", type="primary", width="stretch")
        if ok:
            data = dict(description=description, category_id=category, amount=amount, issue_date=issue,
                        first_due_date=first_due, installments=installments, interval_days=interval)
            if kind.key == "payable":
                data["supplier_id"] = party
                run(finance_service.create_manual_payable, data,
                    success=lambda ids: f"{len(ids)} conta(s) a pagar lançada(s).")
            else:
                data["customer_id"] = party
                run(finance_service.create_manual_receivable, data,
                    success=lambda ids: f"{len(ids)} conta(s) a receber lançada(s).")

    _dlg()


def detail_panel(kind: Kind, title: dict) -> None:
    with st.container(border=True):
        left, right = st.columns([3, 2], vertical_alignment="center")
        with left:
            st.markdown(f"#### {title['description']}")
            badges(status_badge("account.situation", title["situation"]),
                   status_badge(kind.source_domain, title["source"]),
                   badge_html(f"Parcela {title['installment']}/{title['total_installments']}", "neutral"))
        with right:
            b1, b2 = st.columns(2)
            if title["status"] == "open":
                if b1.button(kind.settle_verb, type="primary", icon=":material/check:", width="stretch"):
                    settle_dialog(kind, title)
                if title["source"] == "manual":
                    if b2.button("Cancelar", icon=":material/block:", width="stretch"):
                        confirm_dialog(
                            "Cancelar conta",
                            [f"cancelar o título de {fmt.brl(title['net_amount'])}",
                             "manter o registro no histórico com o motivo informado"],
                            lambda reason: finance_service.cancel_manual(kind.key, title["id"], reason),
                            success="Conta cancelada.",
                        )
                else:
                    b2.button("Cancelar", disabled=True, width="stretch",
                              help="Gerada por outro módulo: cancele o documento de origem.")
            elif title["status"] == kind.settled_status:
                can_reverse = has_role("manager")
                if b1.button("Estornar baixa", icon=":material/undo:", width="stretch", disabled=not can_reverse,
                             help=None if can_reverse else "Somente gerente ou administrador."):
                    confirm_dialog(
                        "Estornar baixa",
                        [f"lançar o inverso de {fmt.brl(title.get('amount_paid') or title.get('amount_received'))} "
                         "na conta financeira", "reabrir o título"],
                        lambda reason: finance_service.reverse(kind.key, title["id"], reason),
                        success="Baixa estornada; o título voltou a ficar em aberto.",
                    )

        settled_on = title.get("paid_on") if kind.key == "payable" else title.get("received_on")
        settled_amount = title.get("amount_paid") if kind.key == "payable" else title.get("amount_received")
        items = [
            (kind.party_label, title.get(kind.party_field) or "—"),
            ("Categoria", title["category"]),
            ("Emissão", fmt.date_br(title["issue_date"])),
            ("Vencimento", fmt.date_br(title["due_date"])),
            ("Valor", fmt.brl(title["amount"])),
            ("Valor líquido", fmt.brl(title["net_amount"])),
        ]
        if kind.key == "receivable" and title.get("deducted_amount"):
            items.append(("Abatido (devoluções)", fmt.brl(title["deducted_amount"])))
        if kind.key == "receivable" and title.get("sale_number"):
            items.append(("Venda", title["sale_number"]))
        if settled_on:
            items += [(f"{kind.settled_word} em", fmt.date_br(settled_on)),
                      (f"Valor {kind.settled_word.lower()}", fmt.brl(settled_amount)),
                      ("Juros / desconto", f"{fmt.brl(title['interest'])} / {fmt.brl(title['discount'])}")]
        if title["status"] == "canceled":
            items.append(("Motivo do cancelamento", title.get("cancel_reason") or "—"))
        detail_grid(items)

        entries = safe_load(finance_service.title_entries, kind.key, title["id"], default=[]) or []
        if entries:
            st.markdown("**Lançamentos**")
            data_table(entries, {
                "entry_date": col_date("Data"),
                "account_name": col_text("Conta"),
                "type": col_status("Tipo", "financial_entry.type"),
                "source": col_status("Origem", "financial_entry.source"),
                "amount": col_money("Valor"),
                "description": col_text("Descrição"),
            }, key=f"{kind.key}_entries_{title['id']}", selectable=False)


def titles_section(kind: Kind) -> None:
    f = filters(kind)
    if kind.key == "payable":
        rows = safe_load(finance_service.list_payables, f["situation"], f["due_start"], f["due_end"],
                         f["party"], f["category_id"], None, f["search"], default=[]) or []
    else:
        rows = safe_load(finance_service.list_receivables, f["situation"], f["due_start"], f["due_end"],
                         f["party"], f["category_id"], None, f["search"], default=[]) or []
    if not rows:
        empty_state("Nenhuma conta encontrada com esses filtros.", "receipt_long")
        return
    total = sum((r["net_amount"] for r in rows), Decimal(0))
    st.caption(f"{len(rows)} título(s) · total {fmt.brl(total)}")
    selected = titles_table(kind, rows, key=f"{kind.key}_table")
    if selected is None:
        st.caption("Selecione um título para ver detalhes e ações.")
        return
    detail_panel(kind, selected)
