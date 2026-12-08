"""Base PDF document (fpdf2) with company header and helpers.

Core fonts are Latin-1 only: always pass text through ``safe()``.
Each report function returns ``bytes`` ready for ``st.download_button``.
"""

from __future__ import annotations

from fpdf import FPDF

from app.core import fmt, settings

GREEN = (46, 107, 63)
TEXT = (43, 42, 38)
MUTED = (107, 103, 94)
LINE = (228, 220, 203)
STRAW = (242, 236, 221)

_REPLACEMENTS = {"−": "-", "–": "-", "—": "-", "›": ">", "‹": "<", "•": "-", "“": '"', "”": '"',
                 "’": "'", "‘": "'", "…": "...", "°": "o", "✓": "v"}


def safe(text) -> str:
    s = "" if text is None else str(text)
    for k, v in _REPLACEMENTS.items():
        s = s.replace(k, v)
    return s.encode("latin-1", "replace").decode("latin-1")


class Doc(FPDF):
    def __init__(self, title: str, subtitle: str = "", orientation: str = "P", format_="A4"):
        super().__init__(orientation=orientation, unit="mm", format=format_)
        self.doc_title = title
        self.doc_subtitle = subtitle
        self.set_auto_page_break(auto=True, margin=15)
        self.set_margins(12, 12, 12)
        try:
            self.company = settings.get_text("company.name", "Laticínio")
            self.city = settings.get_text("company.city", "Venturosa/PE")
            self.company_doc = settings.get_text("company.document", "")
        except Exception:
            self.company, self.city, self.company_doc = "Laticínio", "Venturosa/PE", ""
        self.add_page()

    def header(self):
        self.set_text_color(*GREEN)
        self.set_font("Helvetica", "B", 14)
        self.cell(0, 7, safe(self.company), new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 9)
        self.set_text_color(*MUTED)
        extra = f" · CNPJ {self.company_doc}" if self.company_doc else ""
        self.cell(0, 5, safe(f"{self.city}{extra}"), new_x="LMARGIN", new_y="NEXT")
        self.ln(1)
        self.set_text_color(*TEXT)
        self.set_font("Helvetica", "B", 12)
        self.cell(0, 7, safe(self.doc_title), new_x="LMARGIN", new_y="NEXT")
        if self.doc_subtitle:
            self.set_font("Helvetica", "", 9)
            self.set_text_color(*MUTED)
            self.cell(0, 5, safe(self.doc_subtitle), new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*LINE)
        self.line(self.l_margin, self.get_y() + 1, self.w - self.r_margin, self.get_y() + 1)
        self.ln(4)
        self.set_text_color(*TEXT)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 5, safe(f"AgroLac ERP · emitido em {fmt.datetime_br(fmt.now())} · página {self.page_no()}"),
                  align="C")

    # ------------------------------------------------------------------ helpers
    def kv(self, pairs: list[tuple[str, str]], cols: int = 2) -> None:
        width = (self.w - self.l_margin - self.r_margin) / cols
        for i, (k, v) in enumerate(pairs):
            self.set_font("Helvetica", "", 8)
            self.set_text_color(*MUTED)
            x, y = self.get_x(), self.get_y()
            self.cell(width, 4, safe(k))
            self.set_xy(x, y + 4)
            self.set_font("Helvetica", "B", 10)
            self.set_text_color(*TEXT)
            self.cell(width, 5, safe(v))
            if (i + 1) % cols == 0:
                self.set_xy(self.l_margin, y + 11)
            else:
                self.set_xy(x + width, y)
        if len(pairs) % cols:
            self.set_xy(self.l_margin, self.get_y() + 11)
        self.ln(1)

    def table(self, headers: list[str], rows: list[list], widths: list[float], aligns: list[str] | None = None) -> None:
        aligns = aligns or ["L"] * len(headers)
        self.set_font("Helvetica", "B", 9)
        self.set_fill_color(*STRAW)
        for h, w, a in zip(headers, widths, aligns):
            self.cell(w, 7, safe(h), border=0, align=a, fill=True)
        self.ln()
        self.set_font("Helvetica", "", 9)
        for row in rows:
            for value, w, a in zip(row, widths, aligns):
                self.cell(w, 6, safe(value), border="B", align=a)
            self.ln()
        self.ln(2)

    def total_line(self, label: str, value: str, bold: bool = True) -> None:
        self.set_font("Helvetica", "B" if bold else "", 11 if bold else 10)
        self.cell(0, 7, safe(f"{label}: {value}"), align="R", new_x="LMARGIN", new_y="NEXT")

    def note(self, text: str) -> None:
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(*MUTED)
        self.multi_cell(0, 4, safe(text))
        self.set_text_color(*TEXT)

    def to_bytes(self) -> bytes:
        return bytes(self.output())
