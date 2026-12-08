#!/usr/bin/env bash
# Runs once, when the container starts with an empty data volume.
# 1. applies database/migrations/*.sql and database/seeds/*.sql (in order) to $POSTGRES_DB;
# 2. creates an empty "agrolac_test" database for the integration tests.
# Set AGROLAC_SKIP_DEMO=1 to skip the demo master data seed.
set -euo pipefail

run_sql() {
    echo "agrolac-init: $1"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -q -f "$1"
}

for f in /agrolac/migrations/*.sql; do
    run_sql "$f"
done

for f in /agrolac/seeds/*.sql; do
    if [[ "${AGROLAC_SKIP_DEMO:-0}" == "1" && "$f" == *demo* ]]; then
        echo "agrolac-init: skipping $f"
        continue
    fi
    run_sql "$f"
done

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -q \
     -c "create database agrolac_test"
echo "agrolac-init: database '$POSTGRES_DB' ready (+ empty 'agrolac_test' for tests)"
