// Container Apps environment, 4 apps and 4 jobs.
// Until our images are built (useAcrImages = false), every app and job runs Microsoft's public
// quickstart image, so the first infrastructure deploy needs no registry access at all.

@minLength(3)
param prefix string
param location string
param tags object
param workspaceName string
param appInsightsConnectionString string

param useAcrImages bool
param acrLoginServer string
param imageTag string

param identities object // web, api, mocks, invoice, payment, followup → { id, clientId, ... }

param sqlServerFqdn string
param sqlDatabase string
param storageName string
param queueName string
param keyVaultUri string
param openAiBaseUrl string
param workerDeployment string
param reasonerDeployment string
param docIntelEndpoint string
param acsEndpoint string
param emailSender string
param emailAllowList string

var placeholderApp = 'mcr.microsoft.com/k8se/quickstart:latest'
var placeholderJob = 'mcr.microsoft.com/k8se/quickstart-jobs:latest'
var img = {
  web: useAcrImages ? '${acrLoginServer}/uc3/web:${imageTag}' : placeholderApp
  api: useAcrImages ? '${acrLoginServer}/uc3/api:${imageTag}' : placeholderApp
  mock: useAcrImages ? '${acrLoginServer}/uc3/mock:${imageTag}' : placeholderApp
  worker: useAcrImages ? '${acrLoginServer}/uc3/worker:${imageTag}' : placeholderJob
}
// The quickstart image listens on 80; ours: web 8080, api and mocks 8000.
var port = {
  web: useAcrImages ? 8080 : 80
  api: useAcrImages ? 8000 : 80
  mock: useAcrImages ? 8000 : 80
}

resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: workspaceName
}

resource env 'Microsoft.App/managedEnvironments@2025-01-01' = {
  name: '${prefix}-cae'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: law.properties.customerId
        sharedKey: law.listKeys().primarySharedKey
      }
    }
    workloadProfiles: [
      { name: 'Consumption', workloadProfileType: 'Consumption' }
    ]
  }
}

var mockAccName = '${prefix}-mock-acc'
var mockStockName = '${prefix}-mock-stock'

// Settings every container receives. None of these is a secret.
var commonEnv = [
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
  { name: 'SQL_SERVER', value: sqlServerFqdn }
  { name: 'SQL_DATABASE', value: sqlDatabase }
  { name: 'STORAGE_ACCOUNT', value: storageName }
  { name: 'QUEUE_NAME', value: queueName }
  { name: 'KEY_VAULT_URI', value: keyVaultUri }
  { name: 'OPENAI_BASE_URL', value: openAiBaseUrl }
  { name: 'WORKER_DEPLOYMENT', value: workerDeployment }
  { name: 'REASONER_DEPLOYMENT', value: reasonerDeployment }
  { name: 'DOCINT_ENDPOINT', value: docIntelEndpoint }
  { name: 'ACS_ENDPOINT', value: acsEndpoint }
  { name: 'EMAIL_SENDER', value: emailSender }
  { name: 'EMAIL_ALLOW_LIST', value: emailAllowList }
  { name: 'MOCK_ACCOUNTING_URL', value: 'http://${mockAccName}' }
  { name: 'MOCK_STOCK_URL', value: 'http://${mockStockName}' }
  { name: 'IMAGE_TAG', value: imageTag }
]

func registriesFor(use bool, server string, identityId string) array => use ? [ { server: server, identity: identityId } ] : []

func uai(identityId string) object => {
  type: 'UserAssigned'
  userAssignedIdentities: { '${identityId}': {} }
}

// ---------------------------------------------------------------- apps

resource web 'Microsoft.App/containerApps@2025-01-01' = {
  name: '${prefix}-web'
  location: location
  tags: tags
  identity: uai(identities.web.id)
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      ingress: { external: true, targetPort: port.web, transport: 'auto' }
      registries: registriesFor(useAcrImages, acrLoginServer, identities.web.id)
    }
    template: {
      containers: [
        {
          name: 'web'
          image: img.web
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'API_URL', value: 'https://${prefix}-api.${env.properties.defaultDomain}' }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 2 }
    }
  }
}

resource api 'Microsoft.App/containerApps@2025-01-01' = {
  name: '${prefix}-api'
  location: location
  tags: tags
  identity: uai(identities.api.id)
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      ingress: { external: true, targetPort: port.api, transport: 'auto' }
      registries: registriesFor(useAcrImages, acrLoginServer, identities.api.id)
    }
    template: {
      containers: [
        {
          name: 'api'
          image: img.api
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(commonEnv, [
            { name: 'AZURE_CLIENT_ID', value: identities.api.clientId }
            { name: 'SERVICE_NAME', value: 'ap-api' }
          ])
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 3 }
    }
  }
}

resource mockAcc 'Microsoft.App/containerApps@2025-01-01' = {
  name: mockAccName
  location: location
  tags: tags
  identity: uai(identities.mocks.id)
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      // Internal only: reachable from inside the environment, never from the internet.
      ingress: { external: false, targetPort: port.mock, transport: 'auto', allowInsecure: true }
      registries: registriesFor(useAcrImages, acrLoginServer, identities.mocks.id)
    }
    template: {
      containers: [
        {
          name: 'mock'
          image: img.mock
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: concat(commonEnv, [
            { name: 'AZURE_CLIENT_ID', value: identities.mocks.clientId }
            { name: 'SERVICE_NAME', value: 'mock-accounting' }
          ])
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

resource mockStock 'Microsoft.App/containerApps@2025-01-01' = {
  name: mockStockName
  location: location
  tags: tags
  identity: uai(identities.mocks.id)
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      ingress: { external: false, targetPort: port.mock, transport: 'auto', allowInsecure: true }
      registries: registriesFor(useAcrImages, acrLoginServer, identities.mocks.id)
    }
    template: {
      containers: [
        {
          name: 'mock'
          image: img.mock
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: concat(commonEnv, [
            { name: 'AZURE_CLIENT_ID', value: identities.mocks.clientId }
            { name: 'SERVICE_NAME', value: 'mock-stock' }
          ])
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

// ---------------------------------------------------------------- jobs

func jobArgs(use bool, job string) array => use ? [ job ] : []

resource jobInvoice 'Microsoft.App/jobs@2025-01-01' = {
  name: '${prefix}-job-invoice'
  location: location
  tags: tags
  identity: uai(identities.invoice.id)
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Event'
      replicaTimeout: 900
      replicaRetryLimit: 0
      registries: registriesFor(useAcrImages, acrLoginServer, identities.invoice.id)
      eventTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
        scale: {
          minExecutions: 0
          maxExecutions: 4
          pollingInterval: 30
          rules: [
            {
              name: 'new-documents'
              type: 'azure-queue'
              metadata: {
                accountName: storageName
                queueName: queueName
                queueLength: '1'
              }
              identity: identities.invoice.id
            }
          ]
        }
      }
    }
    template: {
      containers: [
        {
          name: 'invoice-agent'
          image: img.worker
          args: jobArgs(useAcrImages, 'invoice-agent')
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(commonEnv, [
            { name: 'AZURE_CLIENT_ID', value: identities.invoice.clientId }
            { name: 'SERVICE_NAME', value: 'invoice-agent' }
          ])
        }
      ]
    }
  }
}

resource jobPayment 'Microsoft.App/jobs@2025-01-01' = {
  name: '${prefix}-job-payment'
  location: location
  tags: tags
  identity: uai(identities.payment.id)
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 3600
      replicaRetryLimit: 0
      registries: registriesFor(useAcrImages, acrLoginServer, identities.payment.id)
      scheduleTriggerConfig: {
        cronExpression: '0 5 * * 1' // Monday 05:00 UTC = 09:00 UAE; the owner's "Run now" starts it manually
        parallelism: 1
        replicaCompletionCount: 1
      }
    }
    template: {
      containers: [
        {
          name: 'payment-agent'
          image: img.worker
          args: jobArgs(useAcrImages, 'payment-agent')
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(commonEnv, [
            { name: 'AZURE_CLIENT_ID', value: identities.payment.clientId }
            { name: 'SERVICE_NAME', value: 'payment-agent' }
          ])
        }
      ]
    }
  }
}

resource jobFollowup 'Microsoft.App/jobs@2025-01-01' = {
  name: '${prefix}-job-followup'
  location: location
  tags: tags
  identity: uai(identities.followup.id)
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 600
      replicaRetryLimit: 0
      registries: registriesFor(useAcrImages, acrLoginServer, identities.followup.id)
      scheduleTriggerConfig: {
        cronExpression: '*/15 * * * *' // housekeeping every 15 min; reminders once a day at 09:00 UAE
        parallelism: 1
        replicaCompletionCount: 1
      }
    }
    template: {
      containers: [
        {
          name: 'followup'
          image: img.worker
          args: jobArgs(useAcrImages, 'followup')
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: concat(commonEnv, [
            { name: 'AZURE_CLIENT_ID', value: identities.followup.clientId }
            { name: 'SERVICE_NAME', value: 'followup' }
          ])
        }
      ]
    }
  }
}

// The Phase 3 proof: started by `status.sh --prove`. It carries the invoice-agent identity
// (storage, queue, models, Document Intelligence, SQL) and the payment-agent identity (email),
// so it tests exactly the access the real agents will use.
resource jobProof 'Microsoft.App/jobs@2025-01-01' = {
  name: '${prefix}-job-proof'
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identities.invoice.id}': {}
      '${identities.payment.id}': {}
    }
  }
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 600
      replicaRetryLimit: 0
      registries: registriesFor(useAcrImages, acrLoginServer, identities.invoice.id)
      manualTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
      }
    }
    template: {
      containers: [
        {
          name: 'proof'
          image: img.worker
          args: jobArgs(useAcrImages, 'proof')
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: concat(commonEnv, [
            { name: 'AZURE_CLIENT_ID', value: identities.invoice.clientId }
            { name: 'INVOICE_CLIENT_ID', value: identities.invoice.clientId }
            { name: 'PAYMENT_CLIENT_ID', value: identities.payment.clientId }
            { name: 'SERVICE_NAME', value: 'proof' }
          ])
        }
      ]
    }
  }
}

output environmentName string = env.name
output defaultDomain string = env.properties.defaultDomain
output webUrl string = 'https://${web.properties.configuration.ingress.fqdn}'
output apiUrl string = 'https://${api.properties.configuration.ingress.fqdn}'
output jobNames object = {
  invoice: jobInvoice.name
  payment: jobPayment.name
  followup: jobFollowup.name
  proof: jobProof.name
}
output appNames object = {
  web: web.name
  api: api.name
  mockAccounting: mockAcc.name
  mockStock: mockStock.name
}
