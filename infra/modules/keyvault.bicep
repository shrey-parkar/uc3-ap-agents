// Key Vault in RBAC mode. It holds one secret: the JWT signing key (set by set-secrets.sh).

@minLength(3)
param prefix string
@minLength(6)
param suffix string
param location string
param tags object

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: '${prefix}-kv-${suffix}'
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    publicNetworkAccess: 'Enabled'
  }
}

output name string = kv.name
output uri string = kv.properties.vaultUri
