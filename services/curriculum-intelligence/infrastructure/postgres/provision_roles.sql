-- Provision service-specific database roles and permissions.
-- Passwords are supplied externally through psql variables.

\set ON_ERROR_STOP on

\getenv owner_password CURRICULUM_INTELLIGENCE_DB_OWNER_PASSWORD
\getenv app_password CURRICULUM_INTELLIGENCE_DB_APP_PASSWORD

-- Create roles only when they do not already exist.
SELECT 'CREATE ROLE curriculum_intelligence_owner LOGIN'
WHERE NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = 'curriculum_intelligence_owner'
)
\gexec

SELECT 'CREATE ROLE curriculum_intelligence_app LOGIN'
WHERE NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = 'curriculum_intelligence_app'
)
\gexec

ALTER ROLE curriculum_intelligence_owner
    PASSWORD :'owner_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

ALTER ROLE curriculum_intelligence_app
    PASSWORD :'app_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

-- Restrict default database access.
REVOKE ALL ON DATABASE curriculum_intelligence FROM PUBLIC;

GRANT CONNECT ON DATABASE curriculum_intelligence
    TO curriculum_intelligence_owner, curriculum_intelligence_app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;

-- Establish the service-owned schema.
CREATE SCHEMA IF NOT EXISTS curriculum_intelligence
    AUTHORIZATION curriculum_intelligence_owner;

REVOKE ALL ON SCHEMA curriculum_intelligence FROM PUBLIC;

GRANT USAGE ON SCHEMA curriculum_intelligence
    TO curriculum_intelligence_app;

-- Grant runtime data access.
GRANT SELECT, INSERT, UPDATE, DELETE
    ON ALL TABLES IN SCHEMA curriculum_intelligence
    TO curriculum_intelligence_app;

GRANT USAGE, SELECT
    ON ALL SEQUENCES IN SCHEMA curriculum_intelligence
    TO curriculum_intelligence_app;

-- Apply permissions automatically to future tables.
ALTER DEFAULT PRIVILEGES
    FOR ROLE curriculum_intelligence_owner
    IN SCHEMA curriculum_intelligence
    GRANT SELECT, INSERT, UPDATE, DELETE
    ON TABLES TO curriculum_intelligence_app;

ALTER DEFAULT PRIVILEGES
    FOR ROLE curriculum_intelligence_owner
    IN SCHEMA curriculum_intelligence
    GRANT USAGE, SELECT
    ON SEQUENCES TO curriculum_intelligence_app;

-- Configure the default application schema.
ALTER ROLE curriculum_intelligence_owner
    IN DATABASE curriculum_intelligence
    SET search_path TO curriculum_intelligence;

ALTER ROLE curriculum_intelligence_app
    IN DATABASE curriculum_intelligence
    SET search_path TO curriculum_intelligence;