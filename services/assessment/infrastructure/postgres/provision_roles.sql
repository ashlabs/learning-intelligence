-- Provision service-specific database roles and permissions.
-- Passwords are supplied externally through psql variables.

\set ON_ERROR_STOP on

\getenv owner_password ASSESSMENT_DB_OWNER_PASSWORD
\getenv app_password ASSESSMENT_DB_APP_PASSWORD

-- Create roles only when they do not already exist.
SELECT 'CREATE ROLE assessment_owner LOGIN'
WHERE NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = 'assessment_owner'
)
\gexec

SELECT 'CREATE ROLE assessment_app LOGIN'
WHERE NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = 'assessment_app'
)
\gexec

ALTER ROLE assessment_owner
    PASSWORD :'owner_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

ALTER ROLE assessment_app
    PASSWORD :'app_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

-- Restrict default database access.
REVOKE ALL ON DATABASE assessment FROM PUBLIC;

GRANT CONNECT ON DATABASE assessment
    TO assessment_owner, assessment_app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;

-- Establish the service-owned schema.
CREATE SCHEMA IF NOT EXISTS assessment
    AUTHORIZATION assessment_owner;

REVOKE ALL ON SCHEMA assessment FROM PUBLIC;

GRANT USAGE ON SCHEMA assessment
    TO assessment_app;

-- Grant runtime data access.
GRANT SELECT, INSERT, UPDATE, DELETE
    ON ALL TABLES IN SCHEMA assessment
    TO assessment_app;

GRANT USAGE, SELECT
    ON ALL SEQUENCES IN SCHEMA assessment
    TO assessment_app;

-- Apply permissions automatically to future tables.
ALTER DEFAULT PRIVILEGES
    FOR ROLE assessment_owner
    IN SCHEMA assessment
    GRANT SELECT, INSERT, UPDATE, DELETE
    ON TABLES TO assessment_app;

ALTER DEFAULT PRIVILEGES
    FOR ROLE assessment_owner
    IN SCHEMA assessment
    GRANT USAGE, SELECT
    ON SEQUENCES TO assessment_app;

-- Configure the default application schema.
ALTER ROLE assessment_owner
    IN DATABASE assessment
    SET search_path TO assessment;

ALTER ROLE assessment_app
    IN DATABASE assessment
    SET search_path TO assessment;
