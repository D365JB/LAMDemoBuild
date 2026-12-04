param(
    [Parameter(Mandatory)][ValidateSet('export', 'import')][string]$Action,
    [Parameter(Mandatory)][string]$Org,
    [switch]$Managed,
    [string[]]$Solutions = @('LamCore', 'LamSales', 'LamService', 'LamFieldService', 'LamIntegration', 'LamAgents', 'LamPortal')
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$out = Join-Path $root 'solutions'
New-Item -ItemType Directory -Force $out | Out-Null

pac auth create --environment $Org | Out-Null

foreach ($s in $Solutions) {
    $zip = Join-Path $out "$s.zip"
    $mzip = Join-Path $out "${s}_managed.zip"
    if ($Action -eq 'export') {
        $exists = pac solution list | Select-String -SimpleMatch " $s "
        if (-not $exists) { Write-Host "skip $s (not in org)"; continue }
        pac solution export --name $s --path $zip --overwrite
        pac solution export --name $s --path $mzip --managed --overwrite
        pac solution unpack --zipfile $zip --folder (Join-Path $out "src\$s") --allowDelete --allowWrite
        Write-Host "exported $s"
    }
    else {
        $file = if ($Managed) { $mzip } else { $zip }
        if (-not (Test-Path $file)) { Write-Host "skip $s (no package)"; continue }
        $settings = Join-Path $out "$s.settings.json"
        if (Test-Path $settings) {
            pac solution import --path $file --settings-file $settings --publish-changes --activate-plugins
        }
        else {
            pac solution import --path $file --publish-changes --activate-plugins
        }
        Write-Host "imported $s"
    }
}
