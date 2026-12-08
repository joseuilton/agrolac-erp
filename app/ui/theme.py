"""Design tokens and global CSS ("Do curral ao balcão", docs/04 Part B)."""

from __future__ import annotations

import streamlit as st

COLORS = {
    "primary": "#2E6B3F",
    "primary_dark": "#1F4A2C",
    "primary_soft": "#E3EFE3",
    "bg": "#FBF8F1",
    "straw": "#F2ECDD",
    "card": "#FFFFFF",
    "butter": "#E8B23A",
    "butter_soft": "#FBF0D2",
    "earth": "#8A5A2B",
    "text": "#2B2A26",
    "muted": "#6B675E",
    "border": "#E4DCCB",
    "inflow": "#2E7D32",
    "outflow": "#C0573E",
}

TONES = {
    "success": ("#2E7D32", "#E6F2E6"),
    "warning": ("#9A6A00", "#FBF0D2"),
    "danger": ("#B3261E", "#F9E3E1"),
    "info": ("#2F6690", "#E2EDF5"),
    "neutral": ("#6B675E", "#EFEAE0"),
}

MODULES = {
    "home": ("#2E6B3F", ":material/dashboard:"),
    "herd": ("#8A5A2B", ":material/pets:"),
    "purchasing": ("#2F6690", ":material/shopping_cart:"),
    "production": ("#C98A1B", ":material/factory:"),
    "inventory": ("#C8642C", ":material/inventory_2:"),
    "sales": ("#2A8C82", ":material/point_of_sale:"),
    "logistics": ("#5B6B7A", ":material/local_shipping:"),
    "finance": ("#6E4B8B", ":material/payments:"),
    "master": ("#2E6B3F", ":material/folder_shared:"),
    "admin": ("#6B675E", ":material/admin_panel_settings:"),
    "analytics": ("#2F6690", ":material/insights:"),
}

CHART_SEQUENCE = ["#2E6B3F", "#E8B23A", "#2F6690", "#C8642C", "#6E4B8B", "#2A8C82", "#8A5A2B"]

_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600&family=Inter:wght@400;500;600;700&display=swap');

html, body, [data-testid="stAppViewContainer"], .stMarkdown, button, input, textarea, select {
  font-family: 'Inter', sans-serif;
}
[data-testid="stAppViewContainer"] .block-container { padding-top: 1.6rem; max-width: 1440px; }

/* Page header */
.al-header { display:flex; align-items:center; gap:14px; margin: 0 0 .35rem 0; }
.al-header-icon { width:44px; height:44px; border-radius:12px; display:grid; place-items:center;
  color:#fff; font-size:22px; flex: 0 0 44px; }
.al-header-icon span { font-family: 'Material Symbols Rounded'; font-size: 24px; line-height: 1; }
.al-title { font-family:'Fraunces', serif; font-weight:600; font-size:30px; color:#2B2A26;
  margin:0; line-height:1.15; }
.al-sub { color:#6B675E; font-size:14px; margin:2px 0 0 0; }

/* KPI card */
.al-kpi { background:#FFFFFF; border:1px solid #E4DCCB; border-radius:12px; padding:14px 16px;
  box-shadow:0 1px 2px rgba(43,42,38,.06), 0 1px 3px rgba(43,42,38,.08); height:100%; }
.al-kpi-label { font-size:11.5px; letter-spacing:.06em; text-transform:uppercase; color:#6B675E;
  font-weight:600; margin-bottom:4px; }
.al-kpi-value { font-size:26px; font-weight:700; color:#2B2A26; font-variant-numeric: tabular-nums;
  line-height:1.2; }
.al-kpi-foot { font-size:12.5px; color:#6B675E; margin-top:4px; }
.al-kpi.tone-danger  { border-left:4px solid #B3261E; }
.al-kpi.tone-warning { border-left:4px solid #E8B23A; }
.al-kpi.tone-success { border-left:4px solid #2E7D32; }
.al-kpi.tone-info    { border-left:4px solid #2F6690; }
.al-up { color:#2E7D32; font-weight:600; } .al-down { color:#C0573E; font-weight:600; }

/* Badges */
.al-badge { display:inline-block; padding:2px 10px; border-radius:999px; font-size:12px;
  font-weight:600; line-height:1.6; white-space:nowrap; }

/* Alert rows */
.al-alert { display:flex; gap:10px; align-items:flex-start; padding:8px 10px; border-radius:10px;
  margin-bottom:6px; font-size:14px; }

/* Empty state */
.al-empty { text-align:center; padding:28px 12px; color:#6B675E; background:#FFFFFF;
  border:1px dashed #E4DCCB; border-radius:12px; }
.al-empty .ico { font-family:'Material Symbols Rounded'; font-size:40px; color:#C9BFA9; }

/* Capacity bar */
.al-bar { background:#EFEAE0; border-radius:999px; height:10px; overflow:hidden; }
.al-bar > div { height:100%; border-radius:999px; }

/* Stepper */
.al-steps { display:flex; gap:6px; align-items:center; flex-wrap:wrap; font-size:13px; }
.al-step { padding:3px 10px; border-radius:999px; background:#EFEAE0; color:#6B675E; }
.al-step.done { background:#E6F2E6; color:#2E7D32; }
.al-step.now { background:#2E6B3F; color:#fff; font-weight:600; }

/* Cards and containers */
[data-testid="stVerticalBlockBorderWrapper"] { border-radius:12px; }
div[data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; }
section[data-testid="stSidebar"] { border-right:1px solid #E4DCCB; }
.al-brand { font-family:'Fraunces', serif; font-size:22px; font-weight:600; color:#1F4A2C; margin:0; }
.al-brand-sub { font-size:12.5px; color:#6B675E; margin-top:-2px; }
.al-muted { color:#6B675E; font-size:13px; }

/* Product tiles (POS) */
.al-tile-name { font-weight:600; font-size:14.5px; line-height:1.25; min-height:36px; }
.al-tile-price { font-size:18px; font-weight:700; color:#1F4A2C; font-variant-numeric: tabular-nums; }
.al-tile-stock { font-size:12px; color:#6B675E; }

@media (max-width: 640px) {
  .al-title { font-size:24px; }
  .al-kpi-value { font-size:22px; }
}
</style>
"""


def apply_theme() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
