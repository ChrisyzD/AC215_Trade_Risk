-- Least privilege for the collector, as the NOLOGIN role collector_writer. Run as an admin in the metadata
-- database after schema.sql; safe to run again (e.g. after a schema change).
-- The login user is created separately and only joins this role, e.g. in psql:
--   CREATE ROLE collector LOGIN IN ROLE collector_writer;  \password collector
-- Do not create it with gcloud / the console without --database-roles: Cloud SQL then makes it a
-- cloudsqlsuperuser member (CREATEROLE, CREATEDB), which no grant below can take away.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'collector_writer') THEN
        CREATE ROLE collector_writer NOLOGIN;
    END IF;
    -- PUBLIC gets CONNECT and TEMPORARY on every new database; keep this one to the roles granted here
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO collector_writer', current_database());
END
$$;

GRANT USAGE ON SCHEMA ops TO collector_writer;
GRANT SELECT, INSERT, UPDATE ON ops.collector_batches TO collector_writer;  -- the upsert reads the existing row
GRANT INSERT ON ops.collector_runs TO collector_writer;
