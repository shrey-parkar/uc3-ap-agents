// Storage account: 4 private Blob containers + queues.
//   new-documents        the API puts one message per accepted file (no Event Grid since 20 Dec 2026)
//   payment-runs         weekly / Run now / after a rejection: asks the Payment Agent for a run
//   *-local              Stage A: agents running on laptops use these, so they never take Azure's messages
//   *-poison             messages that failed 5 times
// Identity mode: apps reach it with managed identities. Keys mode: apps use the account key, kept
// as a Container Apps secret. Shared-key access stays enabled (keys mode needs it).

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
  'payment-runs'
  'payment-runs-poison'
  'new-documents-local'
  'new-documents-local-poison'
  'payment-runs-local'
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
output paymentQueueName string = queues[2]
