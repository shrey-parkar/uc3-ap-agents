// Storage account: 4 private Blob containers + the intake queue and its poison queue.
// Identity mode: apps reach it with managed identities. Keys mode: apps use the account key, kept
// as a Container Apps secret. Shared-key access stays enabled for both (Event Grid → queue delivery
// and keys mode need it); turning it off needs role assignments.

@minLength(3)
param prefix string
@minLength(6)
param suffix string
param location string
param tags object

var containers = [
  'documents'
  'outputs'
  'archive'
  'di-cache'
]
var queues = [
  'new-documents'
  'new-documents-poison'
]

resource st 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: toLower('${prefix}st${suffix}')
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: true
    publicNetworkAccess: 'Enabled'
    accessTier: 'Hot'
  }
}

resource blob 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: st
  name: 'default'
  properties: {
    deleteRetentionPolicy: { enabled: true, days: 7 }
    containerDeleteRetentionPolicy: { enabled: true, days: 7 }
  }
}

resource ctr 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = [for c in containers: {
  parent: blob
  name: c
  properties: { publicAccess: 'None' }
}]

resource qs 'Microsoft.Storage/storageAccounts/queueServices@2023-05-01' = {
  parent: st
  name: 'default'
}

resource q 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' = [for name in queues: {
  parent: qs
  name: name
}]

output name string = st.name
output id string = st.id
output blobEndpoint string = st.properties.primaryEndpoints.blob
output queueEndpoint string = st.properties.primaryEndpoints.queue
output queueName string = queues[0]
