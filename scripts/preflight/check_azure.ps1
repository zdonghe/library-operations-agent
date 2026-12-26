<#
.SYNOPSIS
Milestone 0.2 Azure pre-flight: verifies login context, providers, and regional
model/feature availability without creating any resources.
Requires an authenticated Azure CLI session (az login).
#>
[CmdletBinding()]
param(
    [string]$Location = "canadacentral",
    [string]$OutputPath = "docs/evidence/m0-azure-preflight.json"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-AzJson {
    param([string[]]$Arguments)
    try {
        $out = (& az @Arguments -o json 2>&1 | Out-String)
        if ($LASTEXITCODE -ne 0) {
            return [ordered]@{ ok = $false; error = ($out.Trim() -replace '\s+', ' ') }
        }
        return [ordered]@{ ok = $true; data = ($out | ConvertFrom-Json) }
    } catch {
        return [ordered]@{ ok = $false; error = $_.Exception.Message }
    }
}

$account = Invoke-AzJson @("account", "show")
if (-not $account.ok) {
    Write-Error "Azure CLI is not logged in. Run 'az login --use-device-code' first. Detail: $($account.error)"
    exit 1
}

$providers = @(
    "Microsoft.CognitiveServices",
    "Microsoft.Search",
    "Microsoft.Sql",
    "Microsoft.App",
    "Microsoft.ContainerRegistry",
    "Microsoft.Storage",
    "Microsoft.OperationalInsights",
    "Microsoft.Insights",
    "Microsoft.ManagedIdentity",
    "Microsoft.Authorization",
    "Microsoft.Consumption",
    "Microsoft.DocumentDB"
)

$providerStates = [ordered]@{}
foreach ($p in $providers) {
    $r = Invoke-AzJson @("provider", "show", "-n", $p, "--query", "{namespace:namespace,registrationState:registrationState}")
    $providerStates[$p] = if ($r.ok) { $r.data.registrationState } else { "error: $($r.error)" }
}

$results = [ordered]@{
    capturedAtUtc = (Get-Date).ToUniversalTime().ToString("o")
    location = $Location
    account = [ordered]@{
        subscriptionName = $account.data.name
        subscriptionId = $account.data.id
        tenantId = $account.data.tenantId
        userType = $account.data.user.type
    }
    roleAssignments = Invoke-AzJson @("role", "assignment", "list", "--all", "--query", "[].{role:roleDefinitionName,scope:scope}", "--include-inherited")
    locations = Invoke-AzJson @("account", "list-locations", "--query", "[?name=='$Location'].{name:name,displayName:displayName,regionalDisplayName:regionalDisplayName}")
    providers = $providerStates
    cognitiveServicesUsage = Invoke-AzJson @("cognitiveservices", "usage", "list", "-l", $Location)
    cognitiveServicesSkus = Invoke-AzJson @("cognitiveservices", "account", "list-skus", "-l", $Location)
    appServicePlans = Invoke-AzJson @("appservice", "list-locations")
    consumptionBudgets = Invoke-AzJson @("consumption", "budget", "list", "--query", "[]")
    notes = @(
        "This script records observed Azure CLI output only. Resource creation happens later via Bicep/azd.",
        "Confirm Foundry Agent Service prompt-agent support, Azure AI Search semantic ranker availability, and chat/embedding model quotas manually in the Azure portal or with the post-login commands in docs/preflight.md."
    )
}

$directory = Split-Path -Parent $OutputPath
if ($directory -and -not (Test-Path $directory)) { New-Item -ItemType Directory -Path $directory -Force | Out-Null }
$results | ConvertTo-Json -Depth 10 | Set-Content -Path $OutputPath -Encoding utf8
Write-Output "Wrote $OutputPath"
