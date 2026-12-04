# Self-activates the signed-in user's PIM-eligible Azure roles needed to deploy the integration service (forge tenant).
# Skips roles that are already active. Uses the forge az profile.
#   .\infra\pim_activate.ps1 [-Hours 8] [-Justification "..."]
param([int]$Hours = 8, [string]$Justification = 'Build Lam POC demo gap features in the integration service')
$env:AZURE_CONFIG_DIR = "$HOME\.azure-forge"
$sub = az account show --query id -o tsv
$me = az ad signed-in-user show --query id -o tsv
$tok = az account get-access-token --query accessToken -o tsv
$h = @{ Authorization = "Bearer $tok"; 'Content-Type' = 'application/json' }
$api = 'api-version=2020-10-01'
$elig = (Invoke-RestMethod -Headers $h "https://management.azure.com/subscriptions/$sub/providers/Microsoft.Authorization/roleEligibilityScheduleInstances?`$filter=asTarget()&$api").value
$active = (Invoke-RestMethod -Headers $h "https://management.azure.com/subscriptions/$sub/providers/Microsoft.Authorization/roleAssignmentScheduleInstances?`$filter=asTarget()&$api").value
foreach ($e in $elig) {
    $p = $e.properties
    $isActive = $active | ? { $_.properties.roleDefinitionId -eq $p.roleDefinitionId -and $_.properties.scope -eq $p.scope -and
        ([datetime]$_.properties.endDateTime) -gt (Get-Date).AddMinutes(30) }
    $name = $p.expandedProperties.roleDefinition.displayName
    if ($isActive) { Write-Host "active: $name on $($p.scope) until $($isActive[0].properties.endDateTime)"; continue }
    $body = @{ properties = @{ principalId = $me; roleDefinitionId = $p.roleDefinitionId; requestType = 'SelfActivate'; justification = $Justification
            scheduleInfo = @{ startDateTime = (Get-Date).ToUniversalTime().ToString('o'); expiration = @{ type = 'AfterDuration'; duration = "PT${Hours}H" } } } } | ConvertTo-Json -Depth 6
    try {
        $r = Invoke-RestMethod -Method Put -Headers $h -Body $body "https://management.azure.com$($p.scope)/providers/Microsoft.Authorization/roleAssignmentScheduleRequests/$([guid]::NewGuid())?$api"
        Write-Host "activated: $name on $($p.scope) ($($r.properties.status))"
    } catch {
        $msg = $_.ErrorDetails.Message
        if ($msg -match 'ExpirationRule' -and $Hours -gt 4) { & $MyInvocation.MyCommand.Path -Hours 4 -Justification $Justification; return }
        Write-Host "FAILED: $name on $($p.scope): $msg"
    }
}
