-- Provision service-specific database roles and permissions.
-- Passwords are supplied externally through psql variables.

\set ON_ERROR_STOP on

\getenv migrator_password IDENTITY_PROFILE_DB_MIGRATOR_PASSWORD
\getenv app_password IDENTITY_PROFILE_DB_APP_PASSWORD

-- Create roles only when they do not already exist.
SELECT 'CREATE ROLE identity_profile_migrator LOGIN'
WHERE NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = 'identity_profile_migrator'
)
\gexec

SELECT 'CREATE ROLE identity_profile_app LOGIN'
WHERE NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = 'identity_profile_app'
)
\gexec

ALTER ROLE identity_profile_migrator
    PASSWORD :'migrator_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

ALTER ROLE identity_profile_app
    PASSWORD :'app_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

-- Restrict default database access.
REVOKE ALL ON DATABASE identity_profile FROM PUBLIC;

GRANT CONNECT ON DATABASE identity_profile
    TO identity_profile_migrator, identity_profile_app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;

-- Establish the service-owned schema.
CREATE SCHEMA IF NOT EXISTS identity_profile
    AUTHORIZATION identity_profile_migrator;

REVOKE ALL ON SCHEMA identity_profile FROM PUBLIC;

GRANT USAGE ON SCHEMA identity_profile
    TO identity_profile_app;

-- Grant runtime data access.
GRANT SELECT, INSERT, UPDATE, DELETE
    ON ALL TABLES IN SCHEMA identity_profile
    TO identity_profile_app;

GRANT USAGE, SELECT
    ON ALL SEQUENCES IN SCHEMA identity_profile
    TO identity_profile_app;

-- Apply permissions automatically to future tables.
ALTER DEFAULT PRIVILEGES
    FOR ROLE identity_profile_migrator
    IN SCHEMA identity_profile
    GRANT SELECT, INSERT, UPDATE, DELETE
    ON TABLES TO identity_profile_app;

ALTER DEFAULT PRIVILEGES
    FOR ROLE identity_profile_migrator
    IN SCHEMA identity_profile
    GRANT USAGE, SELECT
    ON SEQUENCES TO identity_profile_app;

-- Configure the default application schema.
ALTER ROLE identity_profile_migrator
    IN DATABASE identity_profile
    SET search_path TO identity_profile;

ALTER ROLE identity_profile_app
    IN DATABASE identity_profile
    SET search_path TO identity_profile;