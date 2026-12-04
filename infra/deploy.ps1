# Deploys the Lam integration service (Container Apps) and prints the values provision_integration.py needs.
# Re-runnable: the shared webhook/mock key is read back from the existing app so redeploys don't break the Dataverse webhook.
#   .\infra\deploy.ps1 -DataverseUrl https://<org>.crm.dynamics.com [-ResourceGroup rg-lamdemo-integration] [-Location canadacentral] [-AiMode ai|rules|shadow]
#                      [-OutputFile deploy-output.<org>.json: per-org output; readers pick it up from LAM_DEPLOY_OUTPUT]
#                      [-DemoMailTo someone@example.com -EmailFrom admin@<tenant>.onmicrosoft.com] [-EmailSend auto|draft]
# -AiMode omitted = keep the AI_MODE already on the app (new apps start in 'rules', i.e. no model calls). The email settings work the same way;
# DemoMailTo empty = customer emails stay drafts (run provision/provision_email.py once before enabling sending).
param(
    [Parameter(Mandatory = $true)][string]$DataverseUrl,
    [string]$ResourceGroup = 'rg-lamdemo-integration',
    [string]$Location = 'canadacentral',
    [ValidateSet('', 'ai', 'rules', 'shadow')][string]$AiMode = '',
    [string]$DemoMailTo = $null,
    [string]$EmailFrom = $null,
    [ValidateSet('', 'auto', 'draft')][string]$EmailSend = '',
    [string]$OutputFile = 'deploy-output.json'
)
$ErrorActionPreference = 'Continue'
$env:AZURE_CORE_ONLY_SHOW_ERRORS = 'true'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

# One deploy at a time (several builders share this container app). The handle is released when this process exits.
$lockFile = Join-Path $here '.deploy.lock'
$lock = $null
for ($i = 0; -not $lock; $i++) {
    try { $lock = [IO.File]::Open($lockFile, 'OpenOrCreate', 'ReadWrite', 'None') }
    catch { if ($i % 6 -eq 0) { Write-Host 'Waiting for another deploy to finish...' }; Start-Sleep 10 }
}
foreach ($ns in 'Microsoft.App', 'Microsoft.OperationalInsights', 'Microsoft.CognitiveServices') {
    if ((az provider show -n $ns --query registrationState -o tsv) -ne 'Registered') { az provider register -n $ns --wait | Out-Null }
}
az group create -n $ResourceGroup -l $Location -o none

$key = $null
$existing = az containerapp list -g $ResourceGroup --query "[?starts_with(name,'lamdemo-lamint-')].name | [0]" -o tsv 2>$null
if ($existing) { $key = az containerapp secret show -g $ResourceGroup -n $existing --secret-name lam-key --query value -o tsv 2>$null }
if (-not $key) { $key = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N') }
if (-not $AiMode) {
    if ($existing) { $AiMode = az containerapp show -g $ResourceGroup -n $existing --query "properties.template.containers[0].env[?name=='AI_MODE'].value | [0]" -o tsv 2>$null }
    if (-not $AiMode) { $AiMode = 'rules' }
}
function Get-AppEnv($name) {
    if ($existing) { az containerapp show -g $ResourceGroup -n $existing --query "properties.template.containers[0].env[?name=='$name'].value | [0]" -o tsv 2>$null }
}
if (-not $PSBoundParameters.ContainsKey('DemoMailTo')) { $DemoMailTo = Get-AppEnv 'LAM_DEMO_MAILTO' }
if (-not $PSBoundParameters.ContainsKey('EmailFrom')) { $EmailFrom = Get-AppEnv 'LAM_EMAIL_FROM' }
if (-not $EmailSend) { $EmailSend = Get-AppEnv 'EMAIL_SEND'; if (-not $EmailSend) { $EmailSend = 'auto' } }
$dev = az ad signed-in-user show --query id -o tsv 2>$null
if ($dev) {
    # Skip the developer grant when it already exists under another name (granted outside this template): ARM rejects duplicates
    $aiId = az cognitiveservices account list -g $ResourceGroup --query "[0].id" -o tsv 2>$null
    if ($aiId -and (az role assignment list --scope $aiId --assignee $dev --role 'Cognitive Services OpenAI User' --query "[0].id" -o tsv 2>$null)) { $dev = $null }
}

# Agent prompts + schemas -> infra/agent-pack.json -> AGENT_PACK env var
python (Join-Path $here '..\agents\build_pack.py') (Join-Path $here 'agent-pack.json')
if ($LASTEXITCODE -ne 0) { throw 'Building agent pack failed' }

# Bicep's loadTextContent caps a file at 131,072 characters, so the service (lam_integration.py + integration/ext/*.py) ships gzip+base64
# split across three secrets (mtime=0 keeps the hash stable between deploys)
$pkg = Join-Path $here 'app-code.gz.b64'
$pkg2 = Join-Path $here 'app-code2.gz.b64'
$pkg3 = Join-Path $here 'app-code3.gz.b64'
$pkg4 = Join-Path $here 'app-code4.gz.b64'
$pkg5 = Join-Path $here 'app-code5.gz.b64'
python (Join-Path $here 'pack_code.py') $pkg $pkg2 $pkg3 $pkg4 $pkg5
if ($LASTEXITCODE -ne 0) { throw 'Packaging lam_integration.py failed' }
# Hash computed here: an inline uniqueString() over the embedded files exceeds ARM's 131,072-character expression limit
$codeHash = ((@($pkg, $pkg2, $pkg3, $pkg4, $pkg5, (Join-Path $here '..\integration\mocks.json'), (Join-Path $here 'agent-pack.json')) | % { (Get-FileHash $_ -Algorithm SHA256).Hash }) -join '').Substring(0, 16)

$out = az deployment group create -g $ResourceGroup -f (Join-Path $here 'main.bicep') `
    -p dataverseUrl=$DataverseUrl lamKey=$key aiMode=$AiMode codeHash=$codeHash "demoMailTo=$DemoMailTo" "emailFrom=$EmailFrom" emailSend=$EmailSend @(if ($dev) { "devPrincipalId=$dev" }) --query properties.outputs -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $out) { throw 'Deployment failed' }

$appId = az ad sp show --id $out.principalId.value --query appId -o tsv 2>$null
$prevOut = Join-Path $here $OutputFile
if (-not $appId -and (Test-Path $prevOut)) { $appId = (Get-Content $prevOut -Raw | ConvertFrom-Json).appId }
$result = [ordered]@{
    resourceGroup = $ResourceGroup
    appName       = $out.appName.value
    baseUrl       = $out.baseUrl.value
    webhookUrl    = $out.webhookUrl.value
    principalId   = $out.principalId.value
    appId         = $appId
    aiName        = $out.aiName.value
    aiEndpoint    = $out.aiEndpoint.value
    aiMode        = $AiMode
}
$result | ConvertTo-Json | Set-Content -Encoding ascii (Join-Path $here $OutputFile)
$result | Format-List
$lock.Close()
