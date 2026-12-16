// Container Apps environment, 4 apps and 4 jobs.
// Until our images are built (useAcrImages = false), every app and job runs Microsoft's public
// quickstart image, so the first infrastructure deploy needs no registry access at all.
//
// authMode = 'identity': apps reach Storage, models, Document Intelligence, email and the registry
//   with their managed identities (needs the role assignments in scripts/roles.sh).
// authMode = 'keys': the deployment reads each service key itself (listKeys) and stores it as a
//   Container Apps secret of only the apps that need it. Keys never leave Azure and never appear in
//   outputs, files or the repository. SQL uses managed identities in both modes.

@minLength(3)
param prefix string
param location string
param tags object
param workspaceName string
param appInsightsConnectionString string

param useAcrImages bool
param acrName string
param acrLoginServer string
param imageTag string

@allowed([ 'identity', 'keys' ])
param authMode string
@secure()
param jwtSigningKey string
param foundryName string
param docIntelName string
param acsName string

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
@description('true when Event Grid puts BlobCreated messages on the queue; otherwise ap-api sends them.')
param enableEventGrid bool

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

// ---------------------------------------------------------------- keys mode
// Services whose keys are read in keys mode. They are only used inside `useKeys ? … : …`,
// so identity mode never reads a key.
var useKeys = authMode == 'keys'

resource stRes 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageName
}
resource foundryRes 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: foundryName
}
resource docIntelRes 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: docIntelName
}
resource acsRes 'Microsoft.Communication/communicationServices@2023-04-01' existing = {
  name: acsName
}
resource acrRes 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: acrName
}

// Which secrets each app or job gets:
//   web: registry · api: registry, storage, login key · mocks: registry
//   invoice: registry, storage (+ queue trigger), models, Document Intelligence
//   payment: registry, storage, models, email · followup: registry, storage, email
//   proof: registry, storage, models, Document Intelligence, email
var secretAcr = useKeys && useAcrImages ? [ { name: 'acr-password', value: acrRes.listCredentials().passwords[0].value } ] : []
var secretStorage = useKeys ? [ { name: 'storage-key', value: stRes.listKeys().keys[0].value } ] : []
var secretStorageConn = useKeys
  ? [
      {
        name: 'storage-connection'
        value: 'DefaultEndpointsProtocol=https;AccountName=${storageName};AccountKey=${stRes.listKeys().keys[0].value};EndpointSuffix=${environment().suffixes.storage}'
      }
    ]
  : []
var secretOpenAi = useKeys ? [ { name: 'openai-key', value: foundryRes.listKeys().key1 } ] : []
var secretDocInt = useKeys ? [ { name: 'docint-key', value: docIntelRes.listKeys().key1 } ] : []
var secretAcs = useKeys ? [ { name: 'acs-key', value: acsRes.listKeys().primaryKey } ] : []
var secretJwt = useKeys ? [ { name: 'jwt-signing-key', value: jwtSigningKey } ] : []

// Environment variables that point at those secrets (Container Apps injects the value).
var envStorage = useKeys ? [ { name: 'STORAGE_ACCOUNT_KEY', secretRef: 'storage-key' } ] : []
var envOpenAi = useKeys ? [ { name: 'OPENAI_API_KEY', secretRef: 'openai-key' } ] : []
var envDocInt = useKeys ? [ { name: 'DOCINT_KEY', secretRef: 'docint-key' } ] : []
var envAcs = useKeys ? [ { name: 'ACS_KEY', secretRef: 'acs-key' } ] : []
var envJwt = useKeys ? [ { name: 'JWT_SIGNING_KEY', secretRef: 'jwt-signing-key' } ] : []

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
  { name: 'UC3_AUTH_MODE', value: authMode }
]

// How an app pulls its image: nothing (placeholder image), its identity, or the registry's admin user.
func registriesFor(use bool, keys bool, server string, username string, identityId string) array =>
  !use ? [] : (keys ? [ { server: server, username: username, passwordSecretRef: 'acr-password' } ] : [ { server: server, identity: identityId } ])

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
      registries: registriesFor(useAcrImages, useKeys, acrLoginServer, acrName, identities.web.id)
      secrets: secretAcr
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
      registries: registriesFor(useAcrImages, useKeys, acrLoginServer, acrName, identities.api.id)
      secrets: concat(secretAcr, secretStorage, secretJwt)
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
            { name: 'API_SENDS_QUEUE_MESSAGE', value: enableEventGrid ? 'false' : 'true' }
          ], envStorage, envJwt)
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
      registries: registriesFor(useAcrImages, useKeys, acrLoginServer, acrName, identities.mocks.id)
      secrets: secretAcr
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
      registries: registriesFor(useAcrImages, useKeys, acrLoginServer, acrName, identities.mocks.id)
      secrets: secretAcr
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
      registries: registriesFor(useAcrImages, useKeys, acrLoginServer, acrName, identities.invoice.id)
      secrets: concat(secretAcr, secretStorage, secretStorageConn, secretOpenAi, secretDocInt)
      eventTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
        scale: {
          minExecutions: 0
          maxExecutions: 4
          pollingInterval: 30
          // Identity mode: the trigger reads the queue with the job's identity.
          // Keys mode: with the storage connection secret.
          rules: [
            union(
              {
                name: 'new-documents'
                type: 'azure-queue'
                metadata: {
                  accountName: storageName
                  queueName: queueName
                  queueLength: '1'
                }
              },
              useKeys
                ? { auth: [ { secretRef: 'storage-connection', triggerParameter: 'connection' } ] }
                : { identity: identities.invoice.id }
            )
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
          ], envStorage, envOpenAi, envDocInt)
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
      registries: registriesFor(useAcrImages, useKeys, acrLoginServer, acrName, identities.payment.id)
      secrets: concat(secretAcr, secretStorage, secretOpenAi, secretAcs)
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
          ], envStorage, envOpenAi, envAcs)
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
      registries: registriesFor(useAcrImages, useKeys, acrLoginServer, acrName, identities.followup.id)
      secrets: concat(secretAcr, secretStorage, secretAcs)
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
          ], envStorage, envAcs)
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
      registries: registriesFor(useAcrImages, useKeys, acrLoginServer, acrName, identities.invoice.id)
      secrets: concat(secretAcr, secretStorage, secretOpenAi, secretDocInt, secretAcs)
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
          ], envStorage, envOpenAi, envDocInt, envAcs)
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
