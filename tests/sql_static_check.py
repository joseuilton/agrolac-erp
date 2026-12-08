"""Static SQL checker (no database needed).

Extracts every SQL string literal from app/repositories and app/services, parses it with
the real PostgreSQL parser (pglast) and checks that referenced tables/views and
qualified/unqualified columns exist in the schema defined by database/migrations.

Run:  python -m tests.sql_static_check      (also used by tests/test_sql_static.py)
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pglast
from pglast import ast as A
from pglast.visitors import Visitor

ROOT = Path(__file__).resolve().parents[1]
SQL_START = re.compile(r"^\s*(select|insert|update|delete|with)\b", re.I)
BIND = re.compile(r"(?<![:\w]):([A-Za-z_]\w*)")


# ---------------------------------------------------------------------------- schema
def load_schema() -> dict[str, set[str]]:
    schema: dict[str, set[str]] = {}
    ddl = (ROOT / "database/migrations/001_schema.sql").read_text()
    for stmt in pglast.parse_sql(ddl):
        node = stmt.stmt
        if isinstance(node, A.CreateStmt):
            cols = {e.colname for e in node.tableElts if isinstance(e, A.ColumnDef)}
            schema[node.relation.relname] = cols
    views_sql = (ROOT / "database/migrations/002_views.sql").read_text()
    for stmt in pglast.parse_sql(views_sql):
        node = stmt.stmt
        if isinstance(node, A.ViewStmt):
            schema[node.view.relname] = view_columns(node.query, schema)
    return schema


def view_columns(query, schema) -> set[str]:
    cols: set[str] = set()
    aliases = relation_aliases(query)
    for target in query.targetList or ():
        if target.name:
            cols.add(target.name)
            continue
        val = target.val
        if isinstance(val, A.ColumnRef):
            fields = val.fields
            if isinstance(fields[-1], A.A_Star):
                rel = aliases.get(fields[0].sval) if len(fields) > 1 else None
                if rel and rel in schema:
                    cols |= schema[rel]
            else:
                cols.add(fields[-1].sval)
    return cols


def relation_aliases(select) -> dict[str, str]:
    out: dict[str, str] = {}

    class V(Visitor):
        def visit_RangeVar(self, ancestors, node):
            out[node.alias.aliasname if node.alias else node.relname] = node.relname

    V()(select)
    return out


# ---------------------------------------------------------------------------- extraction
SQL_SHAPE = re.compile(r"\b(from|set|into|returning|values)\b", re.I)


def looks_like_sql(text: str) -> bool:
    return bool(SQL_START.match(text)) and bool(SQL_SHAPE.search(text)) and "``" not in text


def sql_literals(path: Path):
    tree = ast.parse(path.read_text())
    docstrings = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    # literal fragments inside f-strings are checked as part of the whole f-string
    docstrings |= {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
    for node in ast.walk(tree):
        if id(node) in docstrings:
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and looks_like_sql(node.value):
            yield node.lineno, node.value, False
        elif isinstance(node, ast.JoinedStr):
            parts = [v.value if isinstance(v, ast.Constant) else "{X}" for v in node.values]
            text = "".join(str(p) for p in parts)
            if looks_like_sql(text):
                yield node.lineno, text, True


def to_parseable(sql: str) -> str:
    return BIND.sub("$1", sql)


# ---------------------------------------------------------------------------- checking
def check_statement(sql: str, schema: dict[str, set[str]]) -> list[str]:
    problems: list[str] = []
    try:
        stmts = pglast.parse_sql(to_parseable(sql))
    except Exception as exc:  # noqa: BLE001
        return [f"parse error: {exc}"]

    for raw in stmts:
        root = raw.stmt
        ctes: set[str] = set()
        out_aliases: set[str] = set()

        class Collect(Visitor):
            def visit_CommonTableExpr(self, ancestors, node):
                ctes.add(node.ctename)

            def visit_RangeSubselect(self, ancestors, node):
                if node.alias:
                    out_aliases.add(node.alias.aliasname)

            def visit_RangeFunction(self, ancestors, node):
                if node.alias:
                    out_aliases.add(node.alias.aliasname)
                    for c in node.alias.colnames or ():
                        out_aliases.add(c.sval)

            def visit_ResTarget(self, ancestors, node):
                if node.name:
                    out_aliases.add(node.name)

        Collect()(root)

        # every relation must exist
        rels: dict[str, str] = {}

        class Rels(Visitor):
            def visit_RangeVar(self, ancestors, node):
                rels[node.alias.aliasname if node.alias else node.relname] = node.relname
                if node.relname not in schema and node.relname not in ctes:
                    problems.append(f"unknown table/view '{node.relname}'")

        Rels()(root)
        known_rels = {a: r for a, r in rels.items() if r in schema}
        if isinstance(root, (A.InsertStmt, A.UpdateStmt, A.DeleteStmt)):
            target = root.relation.relname
            if target in schema:
                known_rels.setdefault(target, target)
            if isinstance(root, A.InsertStmt) and root.cols and target in schema:
                for c in root.cols:
                    if c.name not in schema[target]:
                        problems.append(f"insert into {target}: unknown column '{c.name}'")
            if isinstance(root, A.UpdateStmt) and target in schema:
                for t in root.targetList:
                    if t.name not in schema[target]:
                        problems.append(f"update {target}: unknown column '{t.name}'")

        all_cols = set().union(*(schema[r] for r in known_rels.values())) if known_rels else set()
        has_unknown_source = bool(ctes or out_aliases & set(rels)) or any(r not in schema for r in rels.values())

        class Cols(Visitor):
            def visit_ColumnRef(self, ancestors, node):
                fields = node.fields
                if isinstance(fields[-1], A.A_Star):
                    return
                names = [f.sval for f in fields if isinstance(f, A.String)]
                if len(names) >= 2:
                    alias, col = names[-2], names[-1]
                    rel = known_rels.get(alias)
                    if rel and col not in schema[rel]:
                        problems.append(f"column '{alias}.{col}' not in {rel}")
                elif len(names) == 1:
                    col = names[0]
                    if (known_rels and not has_unknown_source and col not in all_cols
                            and col not in out_aliases and col not in ctes and col not in rels):
                        problems.append(f"column '{col}' not found in {sorted(set(known_rels.values()))}")

        Cols()(root)
    return problems


def dict_writes(path: Path, schema: dict[str, set[str]]) -> list[str]:
    """uow.insert("table", {...}) / uow.update("table", id, {...}) / update_stamped(uow, "table", id, {...}):
    literal dict keys must be columns of the table."""
    problems = []
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        name = node.func.attr
        args = node.args
        if name == "update_stamped" and len(args) >= 4:
            table_arg, data_arg = args[1], args[3]
        elif name in ("insert", "update") and len(args) >= 2:
            table_arg, data_arg = args[0], args[-1]
        else:
            continue
        if not (isinstance(table_arg, ast.Constant) and isinstance(table_arg.value, str)):
            continue
        table = table_arg.value
        if table not in schema:
            if name in ("insert", "update") and isinstance(data_arg, ast.Dict):
                problems.append(f"{path.relative_to(ROOT)}:{node.lineno}: {name} into unknown table '{table}'")
            continue
        if isinstance(data_arg, ast.Dict):
            for k in data_arg.keys:
                if isinstance(k, ast.Constant) and k.value not in schema[table]:
                    problems.append(f"{path.relative_to(ROOT)}:{node.lineno}: {name} {table}: unknown column '{k.value}'")
    return problems


def run() -> list[str]:
    schema = load_schema()
    report: list[str] = []
    files = sorted((ROOT / "app/repositories").glob("*.py")) + sorted((ROOT / "app/services").glob("*.py")) \
        + sorted((ROOT / "app/reports").glob("*.py"))
    for path in files:
        for line, sql, is_fstring in sql_literals(path):
            if is_fstring:
                sql = sql.replace("{X}", "id")  # dynamic table/column names: best effort
            for p in check_statement(sql, schema):
                if is_fstring and ("unknown table" in p or "'id'" in p or "parse error" in p):
                    continue
                report.append(f"{path.relative_to(ROOT)}:{line}: {p}")
        report.extend(dict_writes(path, schema))
    return report


if __name__ == "__main__":
    issues = run()
    print("\n".join(issues) if issues else "No SQL issues found.")
    sys.exit(1 if issues else 0)
