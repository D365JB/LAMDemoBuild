// Lam Research demo - simulated Lam systems + D365 integration orchestrator on Azure Container Apps.
//   GET  /health                          liveness
//   POST /api/mock/{system}/{operation}   deterministic Lam system fixtures with seeded failures (Kinaxis, SAP S/4, MDM)
//   POST /api/dataverse/webhook           Dataverse webhook -> worker -> retries -> lam_integrationlog + D365 write-back
// No registry, build or storage needed: the stdlib-only Python service (integration/lam_integration.py) and its
// fixtures (integration/mocks.json) are embedded at deploy time (the code as infra/app-code.gz.b64, written by deploy.ps1) and run on the stock Azure Linux Python image.
// AI foundation: an Azure AI Services account (keyless, managed identity only) with 'chat' + 'embed' deployments; agent prompts/schemas
// arrive in AGENT_PACK (infra/agent-pack.json, built by agents/build_pack.py). AI_MODE=rules is the kill switch.
// Deploy with infra/deploy.ps1 (keeps the shared key stable across redeploys).
param location string = resourceGroup().location
param prefix string = 'lamdemo'
param dataverseUrl string
@secure()
@description('Shared key used by the Dataverse webhook and the mock endpoints (x-lam-key header or ?code=).')
param lamKey string
@description('Hash of the shipped code, fixtures and agent pack (deploy.ps1 computes it); a change rolls a new revision.')
param codeHash string = ''
// AI foundation (agents/00-foundation/BLUEPRINT.md)
param aiLocation string = location
param chatModel string = 'gpt-5.4-mini'
param chatModelVersion string = '2026-03-17'
@description('Thousands of tokens per minute for the chat deployment.')
param chatCapacity int = 200
param embedModel string = 'text-embedding-3-small'
param embedModelVersion string = '1'
@allowed([ 'ai', 'rules', 'shadow' ])
@description('ai = model with rules fallback, rules = no model calls (kill switch), shadow = rules result + model logged.')
param aiMode string = 'rules'
@allowed([ '', 'none', 'minimal', 'low', 'medium', 'high' ])
param aiReasoning string = 'low'
@description('Optional: object ID of a developer who runs agents/eval locally (gets the same OpenAI User role).')
param devPrincipalId string = ''

// Outbound customer email (agents/README.md D4). demoMailTo empty = drafts only.
@description('Every customer email is sent to this address instead of the contact (demo routing).')
param demoMailTo string = ''
@description('D365 user whose mailbox sends (server-side sync approved; provision/provision_email.py).')
param emailFrom string = ''
@allowed([ 'auto', 'draft' ])
param emailSend string = 'auto'

var suffix = take(uniqueString(resourceGroup().id), 6)
var appName = '${prefix}-lamint-${suffix}'
var aiName = '${prefix}-ai-${suffix}'
var openAiUserRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd')

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs-${suffix}'
  location: location
  properties: { sku: { name: 'PerGB2018' }, retentionInDays: 30 }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${prefix}-cae-${suffix}'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: logs.properties.customerId, sharedKey: logs.listKeys().primarySharedKey }
    }
  }
}

resource ai 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: aiName
  location: aiLocation
  kind: 'AIServices'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: aiName
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

resource chat 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: ai
  name: 'chat'
  sku: { name: 'GlobalStandard', capacity: chatCapacity }
  properties: {
    model: { format: 'OpenAI', name: chatModel, version: chatModelVersion }
    versionUpgradeOption: 'NoAutoUpgrade'
  }
}

resource embed 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: ai
  name: 'embed'
  sku: { name: 'GlobalStandard', capacity: 100 }
  properties: {
    model: { format: 'OpenAI', name: embedModel, version: embedModelVersion }
  }
  dependsOn: [ chat ]
}

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: appName
  location: location
  identity: { type: 'SystemAssigned' }
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      ingress: { external: true, targetPort: 8080, transport: 'auto', allowInsecure: false }
      secrets: [
        { name: 'lam-key', value: lamKey }
        { name: 'app-code', value: loadTextContent('app-code.gz.b64') }
        { name: 'app-code-2', value: loadTextContent('app-code2.gz.b64') }
        { name: 'app-code-3', value: loadTextContent('app-code3.gz.b64') }
        { name: 'app-code-4', value: loadTextContent('app-code4.gz.b64') }
        { name: 'app-code-5', value: loadTextContent('app-code5.gz.b64') }
      ]
    }
    template: {
      containers: [
        {
          name: 'lam-integration'
          image: 'mcr.microsoft.com/azurelinux/base/python:3.12'
          command: [ 'python3', '-c', 'import base64,gzip,os;exec(compile(gzip.decompress(base64.b64decode(os.environ["APP_CODE"]+os.environ["APP_CODE_2"]+os.environ["APP_CODE_3"]+os.environ["APP_CODE_4"]+os.environ["APP_CODE_5"])),"lam_integration.py","exec"))' ]
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'APP_CODE', secretRef: 'app-code' }
            { name: 'APP_CODE_2', secretRef: 'app-code-2' }
            { name: 'APP_CODE_3', secretRef: 'app-code-3' }
            { name: 'APP_CODE_4', secretRef: 'app-code-4' }
            { name: 'APP_CODE_5', secretRef: 'app-code-5' }
            { name: 'LAM_KEY', secretRef: 'lam-key' }
            { name: 'LAM_FIXTURES', value: loadTextContent('../integration/mocks.json') }
            { name: 'DATAVERSE_URL', value: dataverseUrl }
            { name: 'PORT', value: '8080' }
            { name: 'AOAI_ENDPOINT', value: 'https://${aiName}.openai.azure.com' }
            { name: 'AOAI_DEPLOYMENT', value: chat.name }
            { name: 'AOAI_EMBED_DEPLOYMENT', value: embed.name }
            { name: 'AOAI_REASONING', value: aiReasoning }
            { name: 'AI_MODE', value: aiMode }
            { name: 'LAM_DEMO_MAILTO', value: demoMailTo }
            { name: 'LAM_EMAIL_FROM', value: emailFrom }
            { name: 'EMAIL_SEND', value: emailSend }
            { name: 'AGENT_PACK', value: loadTextContent('agent-pack.json') }
            // forces a new revision whenever the code changes
            { name: 'CODE_HASH', value: codeHash }
          ]
          probes: [
            { type: 'Liveness', httpGet: { path: '/health', port: 8080 }, periodSeconds: 30 }
          ]
        }
      ]
      // single replica: the in-process work queue + sweeper must not run twice
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

resource appOpenAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(ai.id, app.id, openAiUserRole)
  scope: ai
  properties: { roleDefinitionId: openAiUserRole, principalId: app.identity.principalId, principalType: 'ServicePrincipal' }
}

resource devOpenAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(devPrincipalId)) {
  name: guid(ai.id, devPrincipalId, openAiUserRole)
  scope: ai
  properties: { roleDefinitionId: openAiUserRole, principalId: devPrincipalId, principalType: 'User' }
}

output appName string = app.name
output aiName string = ai.name
output aiEndpoint string = 'https://${aiName}.openai.azure.com'
output baseUrl string = 'https://${app.properties.configuration.ingress.fqdn}'
output webhookUrl string = 'https://${app.properties.configuration.ingress.fqdn}/api/dataverse/webhook'
output principalId string = app.identity.principalId
