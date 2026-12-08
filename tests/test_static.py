"""Static consistency checks (no database):

* every SQL statement in the code references existing tables/views/columns;
* every call ``<x>_service.func(...)`` / ``stock_core.func`` / ``finance_core.func`` made by pages,
  services and scripts matches the real function signature (catches cross-module drift).
"""

from __future__ import annotations

import ast
import importlib
import inspect
from pathlib import Path

import pytest

from tests import sql_static_check

ROOT = Path(__file__).resolve().parents[1]


def test_sql_matches_schema():
    pytest.importorskip("pglast")
    issues = sql_static_check.run()
    assert not issues, "\n".join(issues)


def _service_modules() -> dict[str, object]:
    mods = {}
    for path in (ROOT / "app/services").glob("*.py"):
        if path.stem != "__init__":
            mods[path.stem] = importlib.import_module(f"app.services.{path.stem}")
    return mods


def _call_sites():
    files = list((ROOT / "app/pages").glob("*.py")) + list((ROOT / "app/services").glob("*.py")) \
        + list((ROOT / "app/reports").glob("*.py")) + list((ROOT / "scripts").glob("*.py"))
    for path in files:
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)):
                yield path, node, node.func.value.id, node.func.attr
            # run(service.fn, *args) / safe_load(service.fn, *args): check the wrapped call too
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in ("run", "safe_load", "attempt") and node.args):
                target = node.args[1] if node.func.id == "attempt" and len(node.args) > 1 else node.args[0]
                if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                    rest = node.args[2:] if node.func.id == "attempt" else node.args[1:]
                    fake = ast.Call(func=target, args=rest,
                                    keywords=[k for k in node.keywords
                                              if k.arg not in ("success", "rerun", "default")])
                    ast.copy_location(fake, node)
                    yield path, fake, target.value.id, target.attr


def test_service_calls_match_signatures():
    mods = _service_modules()
    problems = []
    for path, call, mod_name, func_name in _call_sites():
        module = mods.get(mod_name)
        if module is None:
            continue
        fn = getattr(module, func_name, None)
        if fn is None:
            problems.append(f"{path.relative_to(ROOT)}:{call.lineno}: {mod_name}.{func_name} does not exist")
            continue
        if not callable(fn) or inspect.isclass(fn):
            continue
        if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
            continue
        try:
            sig = inspect.signature(inspect.unwrap(fn))
            sig.bind(*[None] * len(call.args), **{k.arg: None for k in call.keywords})
        except TypeError as exc:
            problems.append(f"{path.relative_to(ROOT)}:{call.lineno}: {mod_name}.{func_name}: {exc}")
        except ValueError:
            continue
    assert not problems, "\n".join(problems)
