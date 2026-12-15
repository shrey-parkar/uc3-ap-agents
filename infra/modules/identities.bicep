// One user-assigned managed identity per part of the system.
// They exist before the apps, so their access can be granted before anything starts.

@minLength(3)
param prefix string
param location string
param tags object

var parts = [
  'web'
  'api'
  'mocks'
  'invoice'
  'payment'
  'followup'
]

resource ids 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = [for p in parts: {
  name: '${prefix}-id-${p}'
  location: location
  tags: tags
}]

output web object = { id: ids[0].id, name: ids[0].name, clientId: ids[0].properties.clientId, principalId: ids[0].properties.principalId }
output api object = { id: ids[1].id, name: ids[1].name, clientId: ids[1].properties.clientId, principalId: ids[1].properties.principalId }
output mocks object = { id: ids[2].id, name: ids[2].name, clientId: ids[2].properties.clientId, principalId: ids[2].properties.principalId }
output invoice object = { id: ids[3].id, name: ids[3].name, clientId: ids[3].properties.clientId, principalId: ids[3].properties.principalId }
output payment object = { id: ids[4].id, name: ids[4].name, clientId: ids[4].properties.clientId, principalId: ids[4].properties.principalId }
output followup object = { id: ids[5].id, name: ids[5].name, clientId: ids[5].properties.clientId, principalId: ids[5].properties.principalId }
