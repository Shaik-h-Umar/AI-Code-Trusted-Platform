-- db/roles.sql (run once by the DB owner; passwords come from secrets)
-- This file should be executed by a superuser (e.g., postgres or codetrust_owner)
-- Passwords are supplied via psql variables: :migrator_pw and :app_pw

CREATE ROLE codetrust_migrator LOGIN PASSWORD :'migrator_pw';
CREATE ROLE codetrust_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT CONNECT ON DATABASE codetrust TO codetrust_app, codetrust_migrator;
GRANT USAGE ON SCHEMA public TO codetrust_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO codetrust_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO codetrust_app;
ALTER DEFAULT PRIVILEGES FOR ROLE codetrust_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO codetrust_app;
ALTER DEFAULT PRIVILEGES FOR ROLE codetrust_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO codetrust_app;