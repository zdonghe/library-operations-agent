-- Grant the user-assigned container identity least-privilege access to the LibraryOps database.
-- Run this against the LibraryOps database as the Microsoft Entra-only SQL administrator AFTER
-- `azd provision` has created the environment and BEFORE expecting the ops service to migrate/seed.
--
-- Prefer the wrapper, which resolves the identity/server, opens a temporary firewall rule for
-- your current IPv4 address, substitutes the sqlcmd variable safely, retries propagation delays
-- and removes the rule afterwards:
--   pwsh -File scripts/azure/grant_sql_identity.ps1
--
-- Manual invocation requires sqlcmd variable containerIdentityName (not a T-SQL @variable):
--   sqlcmd -S tcp:<server>.database.windows.net,1433 -d LibraryOps -G -U <entra-admin-upn> ^
--     -v containerIdentityName="<container-identity-name>" -b -i scripts/azure/grant_sql_identity.sql
--
-- The application identity receives DML plus DDL only because the proof-of-concept applies EF Core
-- migrations on startup. For production, move migrations to a deployment pipeline identity and
-- remove db_ddladmin from the runtime identity.

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'$(containerIdentityName)')
BEGIN
    CREATE USER [$(containerIdentityName)] FROM EXTERNAL PROVIDER;
END;

ALTER ROLE db_datareader ADD MEMBER [$(containerIdentityName)];
ALTER ROLE db_datawriter ADD MEMBER [$(containerIdentityName)];
ALTER ROLE db_ddladmin ADD MEMBER [$(containerIdentityName)];

SELECT p.name AS principal_name, r.name AS role_name
FROM sys.database_role_members AS m
JOIN sys.database_principals AS r ON r.principal_id = m.role_principal_id
JOIN sys.database_principals AS p ON p.principal_id = m.member_principal_id
WHERE p.name = N'$(containerIdentityName)'
ORDER BY r.name;
