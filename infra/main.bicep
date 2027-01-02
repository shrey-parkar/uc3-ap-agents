// UC3 Accounts-Payable Agents: everything in the resource group EXCEPT role assignments
// (those are in scripts/roles.sh, so whoever holds the permission can run them separately).
//
// Already created by hand and only referenced here by name/endpoint:
//   - Foundry resource (model gpt-5-mini)
//   - Document Intelligence resource (Central India)

targetScope = 'resourceGroup'

@description('Short lowercase prefix for every resource name.')
@minLength(3)
@maxLength(8)
param prefix string = 'uc3ap'

@description('Region for everything we create (Document Intelligence is elsewhere).')
param location string = 'southindia'

param foundryName string
@description('The one model deployment both agents use (decision of 20 Dec 2026).')
param modelDeployment string = 'gpt-5-mini'
param docIntelName string

@description('Signed-in user who becomes the SQL server Entra admin (set by deploy.sh).')
param sqlAdminLogin string
param sqlAdminObjectId string

@description('false = public quickstart images; true = our images from ACR (deploy.sh apps).')
param useAcrImages bool = false
param imageTag string = 'latest'

@description('identity = apps use managed identities + role assignments; keys = apps use service keys kept as Container Apps secrets (no role assignments needed).')
@allowed([ 'identity', 'keys' ])
param authMode string = 'identity'

@description('Keys mode only: the login (JWT) signing key. deploy.sh reuses the current one or creates a new one; never stored in the repository.')
@secure()
param jwtSigningKey string = ''

@description('Semicolon-separated addresses that may receive email.')
param emailAllowList string = ''

@description('SMTP (team Gmail account): host, port, user and the From address. No Event Grid, no ACS.')
param smtpHost string = 'smtp.gmail.com'
param smtpPort string = '587'
param smtpUser string = ''
param emailSender string = ''

@description('The Gmail app password. Set by deploy.sh in its own process; never written to a file.')
@secure()
param smtpPassword string = ''

var tags = {
  project: 'uc3-ap-agents'
  team: 'uc3'
  managedBy: 'bicep'
}
var suffix = take(uniqueString(resourceGroup().id, prefix), 6)

module ids 'modules/identities.bicep' = {
  name: 'identities'
  params: { prefix: prefix, location: location, tags: tags }
}

module mon 'modules/monitoring.bicep' = {
  name: 'monitoring'
  params: { prefix: prefix, location: location, tags: tags }
}

module st 'modules/storage.bicep' = {
  name: 'storage'
  params: { prefix: prefix, suffix: suffix, location: location, tags: tags }
}

module sql 'modules/sql.bicep' = {
  name: 'sql'
  params: {
    prefix: prefix
    suffix: suffix
    location: location
    tags: tags
    adminLogin: sqlAdminLogin
    adminObjectId: sqlAdminObjectId
  }
}

module kv 'modules/keyvault.bicep' = {
  name: 'keyvault'
  params: { prefix: prefix, suffix: suffix, location: location, tags: tags }
}

module acr 'modules/acr.bicep' = {
  name: 'acr'
  params: { prefix: prefix, suffix: suffix, location: location, tags: tags, adminUserEnabled: authMode == 'keys' }
}

module apps 'modules/containerapps.bicep' = {
  name: 'containerapps'
  params: {
    prefix: prefix
    location: location
    tags: tags
    workspaceName: mon.outputs.workspaceName
    appInsightsConnectionString: mon.outputs.appInsightsConnectionString
    useAcrImages: useAcrImages
    acrName: acr.outputs.name
    acrLoginServer: acr.outputs.loginServer
    authMode: authMode
    jwtSigningKey: jwtSigningKey
    foundryName: foundryName
    docIntelName: docIntelName
    imageTag: imageTag
    identities: {
      web: ids.outputs.web
      api: ids.outputs.api
      mocks: ids.outputs.mocks
      invoice: ids.outputs.invoice
      payment: ids.outputs.payment
      followup: ids.outputs.followup
    }
    sqlServerFqdn: sql.outputs.serverFqdn
    sqlDatabase: sql.outputs.databaseName
    storageName: st.outputs.name
    queueName: st.outputs.queueName
    paymentQueueName: st.outputs.paymentQueueName
    keyVaultUri: kv.outputs.uri
    openAiBaseUrl: 'https://${foundryName}.services.ai.azure.com/openai/v1/'
    modelDeployment: modelDeployment
    docIntelEndpoint: 'https://${docIntelName}.cognitiveservices.azure.com/'
    smtpHost: smtpHost
    smtpPort: smtpPort
    smtpUser: smtpUser
    smtpPassword: smtpPassword
    emailSender: empty(emailSender) ? smtpUser : emailSender
    emailAllowList: emailAllowList
  }
}

// Read by the scripts (az deployment group show … --query properties.outputs).
output storageName string = st.outputs.name
output storageId string = st.outputs.id
output queueName string = st.outputs.queueName
output sqlServerName string = sql.outputs.serverName
output sqlServerFqdn string = sql.outputs.serverFqdn
output sqlDatabase string = sql.outputs.databaseName
output keyVaultName string = kv.outputs.name
output acrName string = acr.outputs.name
output acrLoginServer string = acr.outputs.loginServer
output paymentQueueName string = st.outputs.paymentQueueName
output emailSender string = empty(emailSender) ? smtpUser : emailSender
output workspaceCustomerId string = mon.outputs.workspaceCustomerId
output webUrl string = apps.outputs.webUrl
output apiUrl string = apps.outputs.apiUrl
output jobNames object = apps.outputs.jobNames
output appNames object = apps.outputs.appNames
output identityNames object = {
  web: ids.outputs.web.name
  api: ids.outputs.api.name
  mocks: ids.outputs.mocks.name
  invoice: ids.outputs.invoice.name
  payment: ids.outputs.payment.name
  followup: ids.outputs.followup.name
}
output authMode string = authMode
output useAcrImages bool = useAcrImages
output imageTag string = imageTag
