// UC3 Accounts-Payable Agents: everything in the resource group EXCEPT role assignments
// (those are in scripts/roles.sh, so whoever holds the permission can run them separately).
//
// Already created by hand and only referenced here by name/endpoint:
//   - Foundry resource (models gpt-5-mini + gpt-5.4-mini)
//   - Document Intelligence resource (Central India)

targetScope = 'resourceGroup'

@description('Short lowercase prefix for every resource name.')
@minLength(3)
@maxLength(8)
param prefix string = 'uc3ap'

@description('Region for everything we create (Document Intelligence and ACS are elsewhere).')
param location string = 'southindia'

param foundryName string
param workerDeployment string
param reasonerDeployment string
param docIntelName string

@description('Signed-in user who becomes the SQL server Entra admin (set by deploy.sh).')
param sqlAdminLogin string
param sqlAdminObjectId string

@description('false until Microsoft.EventGrid is registered on the subscription (deploy.sh checks).')
param enableEventGrid bool = true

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

@description('Where Communication Services keeps its data.')
param acsDataLocation string = 'India'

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

module eg 'modules/eventgrid.bicep' = if (enableEventGrid) {
  name: 'eventgrid'
  params: {
    prefix: prefix
    location: location
    tags: tags
    storageName: st.outputs.name
    queueName: st.outputs.queueName
  }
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

module acs 'modules/acs.bicep' = {
  name: 'acs'
  params: { prefix: prefix, suffix: suffix, tags: tags, dataLocation: acsDataLocation }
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
    acsName: acs.outputs.name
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
    keyVaultUri: kv.outputs.uri
    openAiBaseUrl: 'https://${foundryName}.services.ai.azure.com/openai/v1/'
    workerDeployment: workerDeployment
    reasonerDeployment: reasonerDeployment
    docIntelEndpoint: 'https://${docIntelName}.cognitiveservices.azure.com/'
    acsEndpoint: acs.outputs.endpoint
    emailSender: acs.outputs.senderAddress
    emailAllowList: emailAllowList
    enableEventGrid: enableEventGrid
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
output acsName string = acs.outputs.name
output emailSender string = acs.outputs.senderAddress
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
output eventGridEnabled bool = enableEventGrid
output authMode string = authMode
output useAcrImages bool = useAcrImages
output imageTag string = imageTag
