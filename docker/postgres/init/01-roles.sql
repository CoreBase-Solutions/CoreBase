-- Optional LOCAL DEVELOPMENT bootstrap; run as a PostgreSQL administrator.
-- Also works with native PostgreSQL against a database named corebase.
-- These public development passwords must never be used in production.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'corebase_app') THEN
    CREATE ROLE corebase_app LOGIN PASSWORD 'corebase_dev';
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'corebase_migrator') THEN
    CREATE ROLE corebase_migrator LOGIN PASSWORD 'corebase_dev' BYPASSRLS;
  END IF;
END
$$;

ALTER ROLE corebase_app NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE corebase_migrator NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS;
ALTER DATABASE corebase OWNER TO corebase_migrator;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO corebase_app;
GRANT CREATE, USAGE ON SCHEMA public TO corebase_migrator;
GRANT CONNECT ON DATABASE corebase TO corebase_app;
