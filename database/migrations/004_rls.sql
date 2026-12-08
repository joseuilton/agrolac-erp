-- =====================================================================
-- AgroLac ERP — 004_rls.sql
-- Supabase security.
--
-- Supabase exposes the "public" schema through its REST API (PostgREST).
-- Without RLS anyone holding the "anon key" could read the data. We enable
-- RLS on every table WITHOUT policies for anon/authenticated, which blocks
-- the public API.
--
-- The application connects directly to PostgreSQL as the table owner
-- (postgres), which is not affected by RLS.
-- =====================================================================
do $$
declare
    t record;
begin
    for t in select tablename from pg_tables where schemaname = 'public'
    loop
        execute format('alter table public.%I enable row level security', t.tablename);
    end loop;
end;
$$;

-- Views are also exposed by the API: revoke access from the public roles.
do $$
declare
    v record;
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        for v in select viewname from pg_views where schemaname = 'public'
        loop
            execute format('revoke all on public.%I from anon, authenticated', v.viewname);
        end loop;
        revoke execute on function next_document_number(text) from anon, authenticated;
    end if;
end;
$$;
