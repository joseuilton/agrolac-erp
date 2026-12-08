"""Apply database migrations and seeds.

Usage:
    DATABASE_URL=postgresql://... python scripts/migrate.py            # migrations + base seeds + demo master data
    DATABASE_URL=postgresql://... python scripts/migrate.py --no-demo  # skip demo master data
    DATABASE_URL=postgresql://... python scripts/migrate.py --reset --yes  # DROP everything first (destructive!)

Without DATABASE_URL, reads [database].url from .streamlit/secrets.toml.
Alternatively paste the files, in order, in the Supabase SQL Editor.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path
import os

import psycopg

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = sorted((ROOT / "database" / "migrations").glob("*.sql"))
SEEDS = sorted((ROOT / "database" / "seeds").glob("*.sql"))


def connection_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        secrets = ROOT / ".streamlit" / "secrets.toml"
        if not secrets.exists():
            sys.exit("Set DATABASE_URL or create .streamlit/secrets.toml")
        url = tomllib.loads(secrets.read_text())["database"]["url"]
    return url.replace("postgresql+psycopg://", "postgresql://")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="drop and recreate the public schema")
    parser.add_argument("--yes", action="store_true", help="confirm --reset")
    parser.add_argument("--no-demo", action="store_true", help="skip demo master data seed")
    args = parser.parse_args()

    with psycopg.connect(connection_url(), autocommit=True) as conn:
        if args.reset:
            if not args.yes:
                sys.exit("--reset deletes ALL data. Re-run with --reset --yes to confirm.")
            print("Dropping schema public ...")
            conn.execute("drop schema if exists public cascade")
            conn.execute("create schema public")
            conn.execute("grant all on schema public to postgres")
            conn.execute("grant usage on schema public to public")

        already = conn.execute(
            "select to_regclass('public.app_user') is not null"
        ).fetchone()[0]
        if already and not args.reset:
            print("Schema already exists — skipping migrations (use --reset --yes to rebuild).")
        else:
            for f in MIGRATIONS:
                print(f"migration  {f.name}")
                conn.execute(f.read_text())

        for f in SEEDS:
            if args.no_demo and "demo" in f.name:
                continue
            print(f"seed       {f.name}")
            conn.execute(f.read_text())
    print("Done.")


if __name__ == "__main__":
    main()
