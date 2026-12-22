\set ON_ERROR_STOP on

SELECT 'CREATE DATABASE assessment_test'
WHERE NOT EXISTS (
    SELECT 1 FROM pg_database
    WHERE datname = 'assessment_test'
)
\gexec

\connect assessment_test

REVOKE ALL ON DATABASE assessment_test FROM PUBLIC;

GRANT CONNECT ON DATABASE assessment_test
    TO assessment_owner, assessment_app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA IF NOT EXISTS assessment
    AUTHORIZATION assessment_owner;

GRANT USAGE ON SCHEMA assessment
    TO assessment_app;

ALTER DEFAULT PRIVILEGES FOR ROLE assessment_owner
    IN SCHEMA assessment
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES
    TO assessment_app;

ALTER ROLE assessment_owner
    IN DATABASE assessment_test
    SET search_path TO assessment;

ALTER ROLE assessment_app
    IN DATABASE assessment_test
    SET search_path TO assessment;
