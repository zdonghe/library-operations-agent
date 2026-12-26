<#
.SYNOPSIS
Collects local tool and environment versions into a JSON evidence file.

.DESCRIPTION
Implements the Milestone 0 pre-flight check. Never records secrets or tokens.
Azure login state is recorded only as a boolean and an error category.
#>
[CmdletBinding()]
param(
    [string]$OutputPath = "docs/evidence/m0-preflight.json"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

function Get-ToolVersion {
    param([string]$Name, [string[]]$Arguments = @("--version"))
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $cmd) {
        return [ordered]@{ installed = $false; path = $null; version = $null }
    }
    $version = $null
    try {
        $output = (& $cmd.Source @Arguments 2>&1 | Out-String).Trim()
        $version = ($output -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -First 1)
    } catch {
        $version = "error: $($_.Exception.Message)"
    }
    return [ordered]@{ installed = $true; path = $cmd.Source; version = $version }
}

function Get-CommandOutput {
    param([string]$Name, [string[]]$Arguments)
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $cmd) { return @{ ok = $false; output = "not installed" } }
    try {
        $out = (& $cmd.Source @Arguments 2>&1 | Out-String).Trim()
        return @{ ok = ($LASTEXITCODE -eq 0); output = $out }
    } catch {
        return @{ ok = $false; output = $_.Exception.Message }
    }
}

$computer = Get-CimInstance Win32_ComputerSystem
$os = Get-CimInstance Win32_OperatingSystem
$systemDrive = ($env:SystemDrive + "\")
$disk = Get-PSDrive -Name ($env:SystemDrive.TrimEnd(":")) -ErrorAction SilentlyContinue

$tools = [ordered]@{
    python = Get-ToolVersion "python" @("--version")
    uv     = Get-ToolVersion "uv" @("--version")
    node   = Get-ToolVersion "node" @("--version")
    npm    = Get-ToolVersion "npm" @("--version")
    pnpm   = Get-ToolVersion "pnpm" @("--version")
    dotnet = Get-ToolVersion "dotnet" @("--version")
    git    = Get-ToolVersion "git" @("--version")
    gh     = Get-ToolVersion "gh" @("--version")
    az     = Get-ToolVersion "az" @("version")
    azd    = Get-ToolVersion "azd" @("version")
    bicep  = Get-ToolVersion "bicep" @("--version")
    make   = Get-ToolVersion "make" @("--version")
    docker = Get-ToolVersion "docker" @("--version")
}

$dotnetSdks = Get-CommandOutput "dotnet" @("--list-sdks")
$dotnetRuntimes = Get-CommandOutput "dotnet" @("--list-runtimes")
if ($dotnetSdks.ok) {
    # Prefer the highest installed SDK line.
    $tools.dotnet.version = (($dotnetSdks.output -split "`r?`n") | Select-Object -Last 1)
}

if ($tools.az.installed) {
    try {
        $azVersionJson = (& az version 2>$null | Out-String)
        $azVersion = $azVersionJson | ConvertFrom-Json
        $tools.az.version = "azure-cli $($azVersion.'azure-cli') (core $($azVersion.'azure-cli-core'))"
    } catch {
        # Keep the raw first line when parsing fails.
    }
}

$dockerServer = [ordered]@{ reachable = $false; version = $null; os = $null; error = $null }
$dockerCmd = Get-Command "docker" -ErrorAction SilentlyContinue
if ($dockerCmd) {
    try {
        $serverJson = (& docker version --format "{{json .Server}}" 2>$null | Out-String).Trim()
        $server = $serverJson | ConvertFrom-Json
        if ($server -and $server.Version) {
            $dockerServer.reachable = $true
            $dockerServer.version = $server.Version
            $dockerServer.os = "$($server.Os)/$($server.Arch)"
        }
    } catch {
        $dockerServer.error = $_.Exception.Message
    }
    if (-not $dockerServer.reachable -and -not $dockerServer.error) {
        $dockerServer.error = "Docker daemon not reachable"
    }
}

$azure = [ordered]@{ loggedIn = $false; subscriptionName = $null; subscriptionId = $null; tenantId = $null; error = $null }
$azCmd = Get-Command "az" -ErrorAction SilentlyContinue
if ($azCmd) {
    try {
        $accountJson = (& az account show --query "{name:name,id:id,tenantId:tenantId,state:state}" -o json 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $accountJson) {
            $account = $accountJson | ConvertFrom-Json
            $azure.loggedIn = $true
            $azure.subscriptionName = $account.name
            $azure.subscriptionId = $account.id
            $azure.tenantId = $account.tenantId
        } else {
            $azure.error = "Not logged in (run az login)"
        }
    } catch {
        $azure.error = "az account show failed"
    }
}

$report = [ordered]@{
    capturedAtUtc = (Get-Date).ToUniversalTime().ToString("o")
    sourceDate = "2026-12-25"
    host = [ordered]@{
        os = $os.Caption
        osVersion = $os.Version
        architecture = $os.OSArchitecture
        logicalProcessors = $computer.NumberOfLogicalProcessors
        memoryGiB = [math]::Round($computer.TotalPhysicalMemory / 1GB, 1)
        systemDrive = $systemDrive
        diskFreeGiB = if ($disk) { [math]::Round($disk.Free / 1GB, 1) } else { $null }
        powershell = $PSVersionTable.PSVersion.ToString()
    }
    tools = $tools
    dotnet = [ordered]@{
        sdkLines = ($dotnetSdks.output -split "`r?`n")
        runtimeLines = ($dotnetRuntimes.output -split "`r?`n")
    }
    docker = [ordered]@{
        client = $tools.docker
        server = $dockerServer
        hostEnvironmentVariable = $env:DOCKER_HOST
        note = "This workstation runs the Docker engine inside WSL2 Ubuntu with systemd and a localhost-bound TCP endpoint for the Windows CLI. This is a local development workaround, not an Azure claim."
    }
    azure = $azure
    versionsCaptured = [ordered]@{
        schema = 1
        notes = "Version strings are verbatim first lines of tool output. See docs/preflight.md for interpretation."
    }
}

$directory = Split-Path -Parent $OutputPath
if ($directory -and -not (Test-Path $directory)) {
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
}
$json = $report | ConvertTo-Json -Depth 8
Set-Content -Path $OutputPath -Value $json -Encoding utf8
Write-Output "Wrote $OutputPath"
