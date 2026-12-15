// Log Analytics (container logs) + Application Insights (traces, errors, custom events).
// A daily ingestion cap keeps a logging bug from becoming a bill.

@minLength(3)
param prefix string
param location string
param tags object

resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-law'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: json('0.5') }
  }
}

resource appi 'Microsoft.Insights/components@2020-02-02' = {
  name: '${prefix}-appi'
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: law.id
    IngestionMode: 'LogAnalytics'
  }
}

output workspaceName string = law.name
output workspaceCustomerId string = law.properties.customerId
output appInsightsConnectionString string = appi.properties.ConnectionString
