# AgroLac ERP — local development database.
#
# PostgreSQL 16 that creates the schema and loads the seeds automatically on the
# FIRST start (empty data volume). Use it through docker-compose.yml at the project root:
#     docker compose up -d db
#
# Production uses Supabase; this image is for local development and tests only.
FROM postgres:16

ENV POSTGRES_DB=agrolac \
    POSTGRES_USER=postgres \
    POSTGRES_PASSWORD=agrolac \
    TZ=America/Recife \
    PGTZ=America/Recife

# SQL files are copied to a separate folder and applied in order by the init script
# (docker-entrypoint-initdb.d does not recurse into subfolders).
COPY migrations/ /agrolac/migrations/
COPY seeds/ /agrolac/seeds/
COPY docker/init-agrolac.sh /docker-entrypoint-initdb.d/10-init-agrolac.sh

# Check over TCP: during initialization the entrypoint runs a temporary server that
# listens only on the Unix socket, so this turns healthy only after init has finished.
HEALTHCHECK --interval=3s --timeout=3s --start-period=10s --retries=30 \
    CMD pg_isready -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" || exit 1
