-- Idempotent provisioning of the non-owner application role lcoh_app.
-- Subject to RLS (it does NOT own the tables). Run as the DB owner/superuser.
-- The password is read from the session GUC myvars.app_password (set by the wrapper),
-- so it never appears in this file.

-- Read the password from the environment (no shell argv exposure, quote-safe).
\getenv app_password LCOH_APP_DB_PASSWORD
SET myvars.app_password = :'app_password';

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lcoh_app') THEN
        EXECUTE format('CREATE ROLE lcoh_app LOGIN PASSWORD %L', current_setting('myvars.app_password'));
    ELSE
        EXECUTE format('ALTER ROLE lcoh_app PASSWORD %L', current_setting('myvars.app_password'));
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO lcoh_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO lcoh_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO lcoh_app;
-- Scoped to objects created BY the owner role (e.g. lcoh / lcoh_test); covers all
-- future Alembic migration tables/sequences automatically.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO lcoh_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO lcoh_app;
