<#
.SYNOPSIS
Grants the Azure Container Apps managed identity access to the LibraryOps Azure SQL database.

.DESCRIPTION
Resolves the Bicep-created resource group, Azure SQL server and user-assigned identity, optionally
adds a temporary Azure SQL firewall rule for the operator's current public IPv4 address, runs
scripts/azure/grant_sql_identity.sql with sqlcmd using Microsoft Entra interactive authentication,
retries while Entra identity propagation completes, and removes the temporary firewall rule in a
finally block.

Requires:
- Azure CLI logged in (`az login`) with permission to read the resource group and manage its SQL
  firewall rules, and to authenticate to Azure SQL as the Entra administrator.
- go-sqlcmd on PATH (`winget install --id Microsoft.Sqlcmd -e`).
#>
[CmdletBinding()]
param(
    [string]$ResourceGroupName = '',
    [string]$ServerName = '',
    [string]$DatabaseName = 'LibraryOps',
    [string]$IdentityName = '',
    [string]$EntraAdminLogin = '',
    [string]$ClientIpAddress = '',
    [switch]$SkipFirewallRule,
    [ValidateRange(1, 20)]
    [int]$RetryCount = 6,
    [ValidateRange(0, 120)]
    [int]$RetryDelaySeconds = 10,
    [string]$EvidencePath = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

function Get-AzdEnvValue {
    param([Parameter(Mandatory = $true)][string]$Name)

    if (-not (Get-Command azd -ErrorAction SilentlyContinue)) {
        return ''
    }
    $value = & azd env get-value $Name 2>$null
    if ($LASTEXITCODE -ne 0) {
        return ''
    }
    return (($value | Select-Object -First 1) -as [string]).Trim()
}

function Assert-Command {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$InstallHint
    )

    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' not found. $InstallHint"
    }
}

Assert-Command -Name 'az' -InstallHint 'Install Azure CLI: https://learn.microsoft.com/cli/azure/install-azure-cli'
Assert-Command -Name 'sqlcmd' -InstallHint 'Install go-sqlcmd: winget install --id Microsoft.Sqlcmd -e (https://learn.microsoft.com/sql/tools/sqlcmd/sqlcmd-utility)'

$null = & az account show --query id -o tsv 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Azure CLI is not logged in. Run 'az login' first."
}

if (-not $ResourceGroupName) {
    $ResourceGroupName = if ($env:AZURE_RESOURCE_GROUP) { $env:AZURE_RESOURCE_GROUP } else { Get-AzdEnvValue -Name 'AZURE_RESOURCE_GROUP' }
}
if (-not $ResourceGroupName) {
    throw 'Resource group not provided. Pass -ResourceGroupName or set AZURE_RESOURCE_GROUP (for example: azd env get-value AZURE_RESOURCE_GROUP).'
}
$null = & az group show -n $ResourceGroupName --query name -o tsv 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Resource group '$ResourceGroupName' was not found in the current subscription."
}

if (-not $ServerName) {
    $servers = @(& az sql server list -g $ResourceGroupName --query '[].name' -o tsv 2>$null | ForEach-Object { ("$_" -as [string]).Trim() } | Where-Object { $_ })
    if ($LASTEXITCODE -ne 0) {
        throw "Could not list Azure SQL servers in resource group '$ResourceGroupName'."
    }
    if ($servers.Count -ne 1) {
        throw "Expected exactly one Azure SQL server in '$ResourceGroupName' but found $($servers.Count). Pass -ServerName."
    }
    $ServerName = $servers[0]
}

$null = & az sql db show -g $ResourceGroupName -s $ServerName -n $DatabaseName --query name -o tsv 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Database '$DatabaseName' was not found on server '$ServerName'."
}

if (-not $IdentityName) {
    $identities = @(& az identity list -g $ResourceGroupName --query "[?ends_with(name, '-id')].name" -o tsv 2>$null | ForEach-Object { ("$_" -as [string]).Trim() } | Where-Object { $_ })
    if ($LASTEXITCODE -ne 0) {
        throw "Could not list user-assigned identities in resource group '$ResourceGroupName'."
    }
    if ($identities.Count -ne 1) {
        throw "Expected exactly one '*-id' user-assigned identity in '$ResourceGroupName' but found $($identities.Count). Pass -IdentityName."
    }
    $IdentityName = $identities[0]
}
if ($IdentityName -notmatch '^[A-Za-z0-9_-]{1,128}$') {
    throw "IdentityName '$IdentityName' contains characters outside [A-Za-z0-9_-] and cannot be substituted safely into the SQL grant script."
}

if ($ServerName -match '\.database\.windows\.net$') {
    $ServerShortName = $ServerName.Split('.')[0]
    $ServerFqdn = $ServerName
}
else {
    $ServerShortName = $ServerName
    $ServerFqdn = @(& az sql server show -g $ResourceGroupName -n $ServerShortName --query fullyQualifiedDomainName -o tsv 2>$null | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0 -or -not $ServerFqdn) {
        throw "Could not resolve the fully qualified domain name for SQL server '$ServerShortName'."
    }
    $ServerFqdn = ("$ServerFqdn" -as [string]).Trim()
}
if (-not $ServerFqdn) {
    throw "Resolved SQL server FQDN is empty for '$ServerName'."
}

if (-not $EntraAdminLogin) {
    $EntraAdminLogin = if ($env:ENTRA_ADMIN_LOGIN) { $env:ENTRA_ADMIN_LOGIN } else { Get-AzdEnvValue -Name 'ENTRA_ADMIN_LOGIN' }
}
if (-not $EntraAdminLogin) {
    $EntraAdminLogin = (& az ad signed-in-user show --query userPrincipalName -o tsv 2>$null | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0 -or -not $EntraAdminLogin) {
        throw 'Could not determine the Entra administrator login from the signed-in user. Pass -EntraAdminLogin.'
    }
    $EntraAdminLogin = ($EntraAdminLogin -as [string]).Trim()
}

$sqlFile = Join-Path $PSScriptRoot 'grant_sql_identity.sql'
if (-not (Test-Path -LiteralPath $sqlFile)) {
    throw "SQL grant script not found: $sqlFile"
}

Write-Host "Target: resourceGroup=$ResourceGroupName server=$ServerFqdn database=$DatabaseName identity=$IdentityName entraAdmin=$EntraAdminLogin"

$createdFirewallRule = $null
$sqlOutput = @()
try {
    if (-not $SkipFirewallRule) {
        if (-not $ClientIpAddress) {
            try {
                $ClientIpAddress = ((Invoke-RestMethod -Uri 'https://api.ipify.org' -TimeoutSec 15) -as [string]).Trim()
            }
            catch {
                throw "Could not detect the public IPv4 address. Pass -ClientIpAddress <ip> or -SkipFirewallRule. Detail: $($_.Exception.Message)"
            }
        }
        $parsedIp = $null
        if (-not [System.Net.IPAddress]::TryParse($ClientIpAddress, [ref]$parsedIp) -or $parsedIp.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
            throw "ClientIpAddress '$ClientIpAddress' is not a valid IPv4 address."
        }
        $ruleName = 'loa-operator-grant-' + (Get-Date -Format 'yyyyMMddHHmmss')
        $createOutput = & az sql server firewall-rule create -g $ResourceGroupName -s $ServerName -n $ruleName --start-ip-address $ClientIpAddress --end-ip-address $ClientIpAddress --only-show-errors -o none 2>&1
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create temporary SQL firewall rule '$ruleName' for $ClientIpAddress`: $($createOutput | Out-String)"
        }
        $createdFirewallRule = $ruleName
        Write-Host "Temporary SQL firewall rule '$ruleName' added for $ClientIpAddress (will be removed on exit)."
    }
    else {
        Write-Host 'Skipping temporary SQL firewall rule (-SkipFirewallRule). Ensure your client IP is already allowed.'
    }

    $attempt = 0
    while ($true) {
        $attempt++
        $sqlOutput = @(& sqlcmd -S "tcp:$ServerFqdn,1433" -d $DatabaseName --authentication-method ActiveDirectoryDefault -l 30 -t 60 -b -v "containerIdentityName=$IdentityName" -i $sqlFile 2>&1)
        $sqlExit = $LASTEXITCODE
        if ($sqlExit -eq 0) {
            break
        }
        $sqlError = ($sqlOutput | Out-String).Trim()
        if ($attempt -ge $RetryCount) {
            throw "sqlcmd failed after $attempt attempt(s) (exit $sqlExit):`n$sqlError"
        }
        Write-Warning "sqlcmd attempt $attempt/$RetryCount failed (exit $sqlExit); retrying in $RetryDelaySeconds s because Entra user propagation can lag. Detail: $sqlError"
        Start-Sleep -Seconds $RetryDelaySeconds
    }

    $sqlOutput | ForEach-Object { Write-Host $_ }
    Write-Host "Granted db_datareader, db_datawriter and db_ddladmin to [$IdentityName] on $ServerName/$DatabaseName."

    if ($EvidencePath) {
        $evidence = [ordered]@{
            generatedAtUtc            = (Get-Date).ToUniversalTime().ToString('o')
            resourceGroup             = $ResourceGroupName
            server                    = $ServerFqdn
            database                  = $DatabaseName
            identityName              = $IdentityName
            entraAdminLogin           = $EntraAdminLogin
            temporaryFirewallRuleUsed = [bool]$createdFirewallRule
            roles                     = @('db_datareader', 'db_datawriter', 'db_ddladmin')
            note                      = 'db_ddladmin is for PoC startup migrations; production should split migrations to a deployment identity.'
            sqlcmdOutput              = @($sqlOutput | ForEach-Object { "$_" })
        }
        $evidenceDirectory = Split-Path -Parent $EvidencePath
        if ($evidenceDirectory -and -not (Test-Path -LiteralPath $evidenceDirectory)) {
            New-Item -ItemType Directory -Path $evidenceDirectory -Force | Out-Null
        }
        $evidence | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $EvidencePath -Encoding utf8NoBOM
        Write-Host "Evidence written to $EvidencePath"
    }
}
finally {
    if ($createdFirewallRule) {
        try {
            $deleteOutput = & az sql server firewall-rule delete -g $ResourceGroupName -s $ServerName -n $createdFirewallRule --only-show-errors -o none 2>&1
            if ($LASTEXITCODE -ne 0) {
                Write-Warning "Could not delete temporary firewall rule '$createdFirewallRule'. Delete it manually. Detail: $($deleteOutput | Out-String)"
            }
            else {
                Write-Host "Temporary firewall rule '$createdFirewallRule' removed."
            }
        }
        catch {
            Write-Warning "Could not delete temporary firewall rule '$createdFirewallRule': $($_.Exception.Message)"
        }
    }
}
