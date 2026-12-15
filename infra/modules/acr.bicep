// Container registry. Identity mode: no admin user; apps pull with their managed identities (AcrPull).
// Keys mode: the admin user is on, so apps can pull with its password (kept as a Container Apps secret).

@minLength(3)
param prefix string
@minLength(6)
param suffix string
param location string
param tags object
@description('true only in keys mode (UC3_AUTH_MODE=keys).')
param adminUserEnabled bool = false

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: toLower('${prefix}acr${suffix}')
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: {
    adminUserEnabled: adminUserEnabled
    publicNetworkAccess: 'Enabled'
  }
}

output name string = acr.name
output loginServer string = acr.properties.loginServer
