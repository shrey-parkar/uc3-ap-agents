// Azure SQL: Entra-only authentication (no SQL password exists anywhere).
// The person deploying becomes the server's Entra admin; apps connect as their managed identities.

@minLength(3)
param prefix string
@minLength(6)
param suffix string
param location string
param tags object
param adminLogin string
param adminObjectId string
@allowed([ 'User', 'Group', 'Application' ])
param adminPrincipalType string = 'User'

resource server 'Microsoft.Sql/servers@2021-11-01' = {
  name: toLower('${prefix}-sql-${suffix}')
  location: location
  tags: tags
  properties: {
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    administrators: {
      administratorType: 'ActiveDirectory'
      azureADOnlyAuthentication: true
      login: adminLogin
      sid: adminObjectId
      principalType: adminPrincipalType
      tenantId: subscription().tenantId
    }
  }
}

// 0.0.0.0 = "allow Azure services" (Container Apps have no fixed outbound address on the
// Consumption plan). Cloud Shell gets a temporary rule only while migrate.sh runs.
resource azure 'Microsoft.Sql/servers/firewallRules@2021-11-01' = {
  parent: server
  name: 'AllowAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

resource db 'Microsoft.Sql/servers/databases@2021-11-01' = {
  parent: server
  name: 'uc3ap'
  location: location
  tags: tags
  sku: {
    name: 'Basic'
    tier: 'Basic'
    capacity: 5
  }
  properties: {
    maxSizeBytes: 2147483648
    requestedBackupStorageRedundancy: 'Local'
  }
}

output serverName string = server.name
output serverFqdn string = server.properties.fullyQualifiedDomainName
output databaseName string = db.name
