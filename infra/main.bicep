// TeagAsk Azure Infrastructure
// This Bicep template deploys the complete TeagAsk infrastructure on Azure

@description('Location for all resources')
param location string = resourceGroup().location

@description('Environment name (development, staging, production)')
@allowed(['development', 'staging', 'production'])
param environment string = 'production'

@description('OpenAI API Key')
@secure()
param openaiApiKey string

@description('Tavily API Key')
@secure()
param tavilyApiKey string

@description('Azure AD Tenant ID for admin authentication')
param azureAdTenantId string

@description('Azure AD Client ID for admin frontend')
param azureAdClientId string

// Variables
var prefix = 'teagask'
var uniqueSuffix = uniqueString(resourceGroup().id)
var publicApiName = '${prefix}-public-api-${environment}'
var adminApiName = '${prefix}-admin-api-${environment}'
var publicFrontendName = '${prefix}-public-${environment}'
var adminFrontendName = '${prefix}-admin-${environment}'
var redisName = '${prefix}-redis-${uniqueSuffix}'
var keyVaultName = '${prefix}-kv-${uniqueSuffix}'
var logAnalyticsName = '${prefix}-logs-${uniqueSuffix}'
var appInsightsName = '${prefix}-insights-${environment}'
var containerEnvName = '${prefix}-env-${environment}'

// Log Analytics Workspace
resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: logAnalyticsName
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

// Application Insights
resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: appInsightsName
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
    publicNetworkAccessForIngestion: 'Enabled'
    publicNetworkAccessForQuery: 'Enabled'
  }
}

// Key Vault for secrets
resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  properties: {
    sku: {
      family: 'A'
      name: 'standard'
    }
    tenantId: subscription().tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
  }
}

// Store secrets in Key Vault
resource openaiSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'openai-api-key'
  properties: {
    value: openaiApiKey
  }
}

resource tavilySecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'tavily-api-key'
  properties: {
    value: tavilyApiKey
  }
}

// Azure Cache for Redis (for task state)
resource redis 'Microsoft.Cache/redis@2023-08-01' = {
  name: redisName
  location: location
  properties: {
    sku: {
      name: 'Basic'
      family: 'C'
      capacity: 0
    }
    enableNonSslPort: false
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Disabled'
  }
}

// Container Apps Environment
resource containerAppEnv 'Microsoft.App/managedEnvironments@2023-11-02-preview' = {
  name: containerEnvName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
    daprAIConnectionString: appInsights.properties.ConnectionString
  }
}

// Public API Container App (chat only)
resource publicApi 'Microsoft.App/containerApps@2023-11-02-preview' = {
  name: publicApiName
  location: location
  properties: {
    managedEnvironmentId: containerAppEnv.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
        traffic: [
          {
            weight: 100
            latestRevision: true
          }
        ]
      }
      secrets: [
        {
          name: 'openai-api-key'
          keyVaultUrl: '${keyVault.properties.vaultUri}secrets/openai-api-key'
          identity: 'system'
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'public-api'
          image: 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest' // Placeholder
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            {
              name: 'OPENAI_API_KEY'
              secretRef: 'openai-api-key'
            }
            {
              name: 'FALKORDB_HOST'
              value: 'falkordb' // Internal service name
            }
            {
              name: 'FALKORDB_PORT'
              value: '6379'
            }
            {
              name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
              value: appInsights.properties.ConnectionString
            }
            {
              name: 'ENVIRONMENT'
              value: environment
            }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: {
                path: '/health'
                port: 8000
              }
              initialDelaySeconds: 10
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/health'
                port: 8000
              }
              initialDelaySeconds: 5
              periodSeconds: 10
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 10
        rules: [
          {
            name: 'http-scaling'
            http: {
              metadata: {
                concurrentRequests: '100'
              }
            }
          }
        ]
      }
    }
  }
  identity: {
    type: 'SystemAssigned'
  }
}

// Admin API Container App (authenticated)
resource adminApi 'Microsoft.App/containerApps@2023-11-02-preview' = {
  name: adminApiName
  location: location
  properties: {
    managedEnvironmentId: containerAppEnv.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8001
        transport: 'http'
        traffic: [
          {
            weight: 100
            latestRevision: true
          }
        ]
      }
      secrets: [
        {
          name: 'openai-api-key'
          keyVaultUrl: '${keyVault.properties.vaultUri}secrets/openai-api-key'
          identity: 'system'
        }
        {
          name: 'tavily-api-key'
          keyVaultUrl: '${keyVault.properties.vaultUri}secrets/tavily-api-key'
          identity: 'system'
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'admin-api'
          image: 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest' // Placeholder
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            {
              name: 'OPENAI_API_KEY'
              secretRef: 'openai-api-key'
            }
            {
              name: 'TAVILY_API_KEY'
              secretRef: 'tavily-api-key'
            }
            {
              name: 'FALKORDB_HOST'
              value: 'falkordb'
            }
            {
              name: 'FALKORDB_PORT'
              value: '6379'
            }
            {
              name: 'REDIS_URL'
              value: 'rediss://${redis.properties.hostName}:6380'
            }
            {
              name: 'AZURE_AD_TENANT_ID'
              value: azureAdTenantId
            }
            {
              name: 'AZURE_AD_CLIENT_ID'
              value: azureAdClientId
            }
            {
              name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
              value: appInsights.properties.ConnectionString
            }
            {
              name: 'ENVIRONMENT'
              value: environment
            }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: {
                path: '/health'
                port: 8001
              }
              initialDelaySeconds: 10
              periodSeconds: 30
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 3
      }
    }
  }
  identity: {
    type: 'SystemAssigned'
  }
}

// FalkorDB Container App (graph database)
resource falkordb 'Microsoft.App/containerApps@2023-11-02-preview' = {
  name: '${prefix}-falkordb-${environment}'
  location: location
  properties: {
    managedEnvironmentId: containerAppEnv.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: false // Internal only
        targetPort: 6379
        transport: 'tcp'
      }
    }
    template: {
      containers: [
        {
          name: 'falkordb'
          image: 'falkordb/falkordb:latest'
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          volumeMounts: [
            {
              volumeName: 'data'
              mountPath: '/data'
            }
          ]
        }
      ]
      volumes: [
        {
          name: 'data'
          storageType: 'AzureFile'
          storageName: 'falkordata'
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 1
      }
    }
  }
}

// Public Frontend (Static Web App)
resource publicFrontend 'Microsoft.Web/staticSites@2023-12-01' = {
  name: publicFrontendName
  location: location
  sku: {
    name: 'Free'
    tier: 'Free'
  }
  properties: {
    buildProperties: {
      appLocation: '/frontend'
      outputLocation: '.next'
    }
  }
}

// Admin Frontend (Static Web App with Azure AD)
resource adminFrontend 'Microsoft.Web/staticSites@2023-12-01' = {
  name: adminFrontendName
  location: location
  sku: {
    name: 'Standard'
    tier: 'Standard'
  }
  properties: {
    buildProperties: {
      appLocation: '/frontend-admin'
      outputLocation: '.next'
    }
  }
}

// Role assignment for Public API to access Key Vault
resource publicApiKeyVaultAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, publicApi.id, 'Key Vault Secrets User')
  scope: keyVault
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6') // Key Vault Secrets User
    principalId: publicApi.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

// Role assignment for Admin API to access Key Vault
resource adminApiKeyVaultAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, adminApi.id, 'Key Vault Secrets User')
  scope: keyVault
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6') // Key Vault Secrets User
    principalId: adminApi.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

// Outputs
output publicApiUrl string = 'https://${publicApi.properties.configuration.ingress.fqdn}'
output adminApiUrl string = 'https://${adminApi.properties.configuration.ingress.fqdn}'
output publicFrontendUrl string = 'https://${publicFrontend.properties.defaultHostname}'
output adminFrontendUrl string = 'https://${adminFrontend.properties.defaultHostname}'
output appInsightsConnectionString string = appInsights.properties.ConnectionString
output keyVaultName string = keyVault.name
