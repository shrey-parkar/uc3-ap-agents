// Container Apps environment, 4 apps and 4 jobs.
// Until our images are built (useAcrImages = false), every app and job runs Microsoft's public
// quickstart image, so the first infrastructure deploy needs no registry access at all.
//
// authMode = 'identity': apps reach Storage, the model, Document Intelligence and the registry
//   with their managed identities (needs the role assignments in scripts/roles.sh).
// authMode = 'keys': the deployment reads each service key itself (listKeys) and stores it as a
//   Container Apps secret of only the apps that need it. Keys never leave Azure and never appear in
//   outputs, files or the repository. SQL uses managed identities in both modes.
// Email is SMTP (team Gmail, app password) in both modes: the password is a Container Apps secret of
// only the jobs that send email (payment, followup, proof). No Event Grid, no ACS (20 Dec 2026).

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

param identities object // web, api, mocks, invoice, payment, followup → { id, clientId, ... }

param sqlServerFqdn string
param sqlDatabase string
param storageName string
param queueName string
param paymentQueueName string
param keyVaultUri string
param openAiBaseUrl string
param modelDeployment string
param docIntelEndpoint string
param smtpHost string
param smtpPort string
param smtpUser string
@secure()
param smtpPassword string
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
resource acrRes 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: acrName
}

// Which secrets each app or job gets:
//   web: registry · api: registry, storage, login key · mocks: registry
//   invoice: registry, storage (+ queue trigger), models, Document Intelligence
//   payment: registry, storage (+ queue trigger), model, SMTP password · followup: registry, storage, SMTP password
//   proof: registry, storage, model, Document Intelligence, SMTP password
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
var secretSmtp = empty(smtpPassword) ? [] : [ { name: 'smtp-password', value: smtpPassword } ]
var secretJwt = useKeys ? [ { name: 'jwt-signing-key', value: jwtSigningKey } ] : []

// Environment variables that point at those secrets (Container Apps injects the value).
var envStorage = useKeys ? [ { name: 'STORAGE_ACCOUNT_KEY', secretRef: 'storage-key' } ] : []
var envOpenAi = useKeys ? [ { name: 'OPENAI_API_KEY', secretRef: 'openai-key' } ] : []
var envDocInt = useKeys ? [ { name: 'DOCINT_KEY', secretRef: 'docint-key' } ] : []
var envSmtp = empty(smtpPassword) ? [] : [ { name: 'SMTP_PASSWORD', secretRef: 'smtp-password' } ]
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
  { name: 'PAYMENT_QUEUE_NAME', value: paymentQueueName }
  { name: 'KEY_VAULT_URI', value: keyVaultUri }
  { name: 'OPENAI_BASE_URL', value: openAiBaseUrl }
  { name: 'MODEL_DEPLOYMENT', value: modelDeployment }
  { name: 'DOCINT_ENDPOINT', value: docIntelEndpoint }
  { name: 'SMTP_HOST', value: smtpHost }
  { name: 'SMTP_PORT', value: smtpPort }
  { name: 'SMTP_USER', value: smtpUser }
  { name: 'EMAIL_SENDER', value: emailSender }
  { name: 'EMAIL_ALLOW_LIST', value: emailAllowList }
  { name: 'MOCK_ACCOUNTING_URL', value: 'http://${mockAccName}' }
  { name: 'MOCK_STOCK_URL', value: 'http://${mockStockName}' }
  { name: 'IMAGE_TAG', value: imageTag }
  { name: 'UC3_AUTH_MODE', value: authMode }
  { name: 'WEB_URL', value: 'https://${prefix}-web.${env.properties.defaultDomain}' }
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
      triggerType: 'Event'
      replicaTimeout: 3600
      replicaRetryLimit: 0
      registries: registriesFor(useAcrImages, useKeys, acrLoginServer, acrName, identities.payment.id)
      secrets: concat(secretAcr, secretStorage, secretStorageConn, secretOpenAi, secretSmtp)
      // Started by a message on payment-runs: the follow-up job's weekly trigger (Monday 09:00 UAE),
      // the owner's Run now (ap-api), or the next version after a rejection. One run at a time.
      eventTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
        scale: {
          minExecutions: 0
          maxExecutions: 1
          pollingInterval: 30
          rules: [
            union(
              {
                name: 'payment-runs'
                type: 'azure-queue'
                metadata: {
                  accountName: storageName
                  queueName: paymentQueueName
                  queueLength: '1'
                }
              },
              useKeys
                ? { auth: [ { secretRef: 'storage-connection', triggerParameter: 'connection' } ] }
                : { identity: identities.payment.id }
            )
          ]
        }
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
          ], envStorage, envOpenAi, envSmtp)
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
      secrets: concat(secretAcr, secretStorage, secretSmtp)
      scheduleTriggerConfig: {
        cronExpression: '*/15 * * * *' // housekeeping, weekly payment trigger, close-out, reminders (once a day each)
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
          ], envStorage, envSmtp)
        }
      ]
    }
  }
}

// The proof: started by `status.sh --prove`. It carries the invoice-agent identity (storage, queue,
// model, Document Intelligence, SQL) and the payment-agent identity, and sends one SMTP test email.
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
      secrets: concat(secretAcr, secretStorage, secretOpenAi, secretDocInt, secretSmtp)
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
          ], envStorage, envOpenAi, envDocInt, envSmtp)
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
