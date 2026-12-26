-- Grant the user-assigned container identity least-privilege access to the LibraryOps database.
-- Run this against the LibraryOps database as the Microsoft Entra-only SQL administrator AFTER
-- `azd provision` has created the environment and BEFORE expecting the ops service to migrate/seed.
--
-- Replace <container-identity-name> with the identity output (for example loa-xxxx-id).
-- NEVER run this as a script with embedded credentials; connect with your own Entra ID login:
--   sqlcmd -S <server>.database.windows.net -d LibraryOps -G -U <entra-admin-upn> -i scripts/azure/grant_sql_identity.sql
--
-- The application identity receives DML plus DDL only because the proof-of-concept applies EF Core
-- migrations on startup. For production, move migrations to a deployment pipeline identity and
-- remove db_ddladmin from the runtime identity.

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'<container-identity-name>')
BEGIN
    CREATE USER [<container-identity-name>] FROM EXTERNAL PROVIDER;
END;

ALTER ROLE db_datareader ADD MEMBER [<container-identity-name>];
ALTER ROLE db_datawriter ADD MEMBER [<container-identity-name>];
ALTER ROLE db_ddladmin ADD MEMBER [<container-identity-name>];
