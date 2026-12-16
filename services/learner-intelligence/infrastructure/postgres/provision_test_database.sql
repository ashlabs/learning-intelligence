\set ON_ERROR_STOP on

SELECT 'CREATE DATABASE learner_intelligence_test'
WHERE NOT EXISTS (
    SELECT 1 FROM pg_database
    WHERE datname = 'learner_intelligence_test'
)
\gexec

\connect learner_intelligence_test

REVOKE ALL ON DATABASE learner_intelligence_test FROM PUBLIC;

GRANT CONNECT ON DATABASE learner_intelligence_test
    TO learner_intelligence_owner, learner_intelligence_app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA IF NOT EXISTS learner_intelligence
    AUTHORIZATION learner_intelligence_owner;

GRANT USAGE ON SCHEMA learner_intelligence
    TO learner_intelligence_app;

ALTER DEFAULT PRIVILEGES FOR ROLE learner_intelligence_owner
    IN SCHEMA learner_intelligence
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES
    TO learner_intelligence_app;

ALTER ROLE learner_intelligence_owner
    IN DATABASE learner_intelligence_test
    SET search_path TO learner_intelligence;

ALTER ROLE learner_intelligence_app
    IN DATABASE learner_intelligence_test
    SET search_path TO learner_intelligence;