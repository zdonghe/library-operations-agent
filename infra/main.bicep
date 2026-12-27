// Library Operations Agent - low-cost development Azure environment.
// All data is synthetic. Authentication uses Microsoft Entra ID / managed identities only:
// no API keys or SQL passwords are written into app settings or images.
//
// Status: authored and Bicep-compiled offline in Milestone 5; NOT deployed because Azure
// authentication is blocked on the workstation (see docs/preflight.md). Treat every API
// version and role assignment as unverified until `azd up` runs and evidence is recorded.

targetScope = 'resourceGroup'

@description('Azure region for all resources. Choose a region where all services and model quotas are available.')
param location string = resourceGroup().location

@description('Container image tag applied by azd deploy (git SHA). Bootstrap placeholder is replaced on first deploy.')
param imageTag string = 'bootstrap'

@description('Microsoft Entra ID user or group object id that becomes the Azure SQL Entra-only administrator.')
param entraAdminObjectId string

@description('Sign-in name (UPN) of the Azure SQL Entra administrator.')
param entraAdminLogin string

@description('Principal type of the Entra SQL administrator and data-plane operator role assignments.')
@allowed(['User', 'Group'])
param entraAdminPrincipalType string = 'User'

@description('Monthly budget amount for this resource group. Confirm during Azure pre-flight before deploying.')
@minValue(1)
param budgetAmountUsd int = 10

@description('Email addresses that receive budget alerts.')
param budgetAlertEmails array = []

@description('Azure AI Search SKU name: free is preferred for the proof-of-concept when semantic ranker is available.')
@allowed(['free', 'basic'])
param searchSku string = 'free'

@description('Chat model deployment name used by Agent Framework and the Foundry policy agent. Must have quota in the chosen region.')
param chatModelName string = 'gpt-4.1-mini'
@description('Embedding model deployment name used for indexing and retrieval.')
param embeddingModelName string = 'text-embedding-3-small'

var suffix = uniqueString(resourceGroup().id)
var namePrefix = 'loa-${suffix}'
var bootstrapImage = 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest'
var searchName = '${namePrefix}-search'
var foundryName = '${namePrefix}-foundry'
var safetyName = '${namePrefix}-safety'
var sqlServerName = '${namePrefix}-sql'
var sqlDatabaseName = 'LibraryOps'
var acrName = 'loa${suffix}'
var storageName = 'loa${suffix}'
var logsName = '${namePrefix}-logs'
var appInsightsName = '${namePrefix}-appi'
var environmentName = '${namePrefix}-env'
var identityName = '${namePrefix}-id'
var checkpointContainerName = 'workflow-checkpoints'
var searchConnectionName = 'library-policy-search'

// Built-in role definition ids
var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var blobDataContributorRole = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
var searchServiceContributorRole = '7ca78c08-252a-4471-8644-bb5ff32d4ba0'
var searchIndexDataContributorRole = '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
var searchIndexDataReaderRole = '1407120a-92aa-4202-b7e9-c0e197c71c8f'
var foundryUserRole = '53ca6127-db72-4b80-b1b0-d745d6d5456d'
var foundryProjectManagerRole = 'eadc314b-1a2d-4efa-be10-5d325db5065e'
var cognitiveServicesUserRole = 'a97b65f3-24c7-4388-baec-2e87135dc908'
var monitoringMetricsPublisherRole = '3913510d-42f4-4e42-8a64-420c390055eb'

// ----------------------------------------------------------------------------- identity
resource containerIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: identityName
  location: location
}

// ----------------------------------------------------------------------------- observability
resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: logsName
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
    features: {
      enableLogAccessUsingOnlyResourcePermissions: true
    }
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: appInsightsName
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
    DisableIpMasking: false
    IngestionMode: 'LogAnalytics'
  }
}

// ----------------------------------------------------------------------------- container registry
resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: acrName
  location: location
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: false
    dataEndpointEnabled: false
    publicNetworkAccess: 'Enabled'
    networkRuleBypassOptions: 'AzureServices'
    policies: {
      quarantinePolicy: {
        status: 'disabled'
      }
    }
  }
}

// ----------------------------------------------------------------------------- checkpoint storage
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageName
  location: location
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    publicNetworkAccess: 'Enabled'
    accessTier: 'Hot'
    networkAcls: {
      defaultAction: 'Allow'
      bypass: 'AzureServices'
      ipRules: []
      virtualNetworkRules: []
    }
  }
}

resource blobServices 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
  properties: {
    deleteRetentionPolicy: {
      enabled: true
      days: 7
    }
  }
}

resource checkpointContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobServices
  name: checkpointContainerName
  properties: {
    publicAccess: 'None'
  }
}

// ----------------------------------------------------------------------------- Azure AI Search
resource search 'Microsoft.Search/searchServices@2025-05-01' = {
  name: searchName
  location: location
  sku: {
    name: searchSku
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    replicaCount: 1
    partitionCount: 1
    hostingMode: 'Default'
    publicNetworkAccess: 'enabled'
    semanticSearch: 'free'
    disableLocalAuth: true
  }
}

// ----------------------------------------------------------------------------- Microsoft Foundry (AIServices account + project + deployments)
resource foundry 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: foundryName
  location: location
  kind: 'AIServices'
  sku: {
    name: 'S0'
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    customSubDomainName: foundryName
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: true
    allowProjectManagement: true
    networkAcls: {
      defaultAction: 'Allow'
    }
  }
}

resource foundryProject 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: foundry
  name: 'library-ops'
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    displayName: 'Library Operations Agent (synthetic PoC)'
    description: 'Synthetic proof-of-concept project. Not production.'
  }
}

// Foundry project connection used by the policy prompt agent's Azure AI Search tool.
// AAD auth uses the Foundry project/account managed identity (granted Search Index Data Reader below).
// The operator role assignments below let the deployment/indexing scripts manage index schema and data.
resource foundrySearchConnection 'Microsoft.CognitiveServices/accounts/projects/connections@2025-06-01' = {
  parent: foundryProject
  name: searchConnectionName
  properties: {
    category: 'CognitiveSearch'
    target: 'https://${search.name}.search.windows.net'
    authType: 'AAD'
    isSharedToAll: false
    metadata: {
      indexName: 'library-policy-sections'
    }
  }
}

resource chatDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: foundry
  name: chatModelName
  dependsOn: [foundryProject, embeddingDeployment]
  sku: {
    name: 'GlobalStandard'
    capacity: 100
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: chatModelName
      version: '2025-04-14'
    }
    raiPolicyName: 'Microsoft.DefaultV2'
  }
}

resource embeddingDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: foundry
  name: embeddingModelName
  dependsOn: [foundryProject]
  sku: {
    name: 'GlobalStandard'
    capacity: 50
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: embeddingModelName
      version: '1'
    }
    raiPolicyName: 'Microsoft.DefaultV2'
  }
}

// ----------------------------------------------------------------------------- Azure AI Content Safety (Prompt Shields)
resource contentSafety 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: safetyName
  location: location
  kind: 'ContentSafety'
  sku: {
    name: 'S0'
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    customSubDomainName: safetyName
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: true
  }
}

// ----------------------------------------------------------------------------- Azure SQL (Entra-only authentication)
resource sqlServer 'Microsoft.Sql/servers@2023-08-01' = {
  name: sqlServerName
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    restrictOutboundNetworkAccess: 'Disabled'
    administrators: {
      administratorType: 'ActiveDirectory'
      principalType: entraAdminPrincipalType
      login: entraAdminLogin
      sid: entraAdminObjectId
      tenantId: tenant().tenantId
      azureADOnlyAuthentication: true
    }
  }
}

resource sqlAllowAzure 'Microsoft.Sql/servers/firewallRules@2023-08-01' = {
  parent: sqlServer
  name: 'AllowAllAzureIps'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

resource sqlDatabase 'Microsoft.Sql/servers/databases@2023-08-01' = {
  parent: sqlServer
  name: sqlDatabaseName
  location: location
  sku: {
    name: 'Basic'
    tier: 'Basic'
    capacity: 5
  }
  properties: {
    zoneRedundant: false
    requestedBackupStorageRedundancy: 'Local'
  }
}

// ----------------------------------------------------------------------------- Container Apps environment
resource containerEnvironment 'Microsoft.App/managedEnvironments@2026-07-01' = {
  name: environmentName
  location: location
  properties: {
    environmentMode: 'ConsumptionOnly'
    zoneRedundant: false
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

// ----------------------------------------------------------------------------- Container Apps
var commonEnv = [
  {
    name: 'LIBRARY_OPS_MODE'
    value: 'live'
  }
  {
    name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
    value: appInsights.properties.ConnectionString
  }
  {
    name: 'AZURE_TENANT_ID'
    value: tenant().tenantId
  }
  {
    name: 'AZURE_SUBSCRIPTION_ID'
    value: subscription().subscriptionId
  }
  {
    name: 'AZURE_CLIENT_ID'
    value: containerIdentity.properties.clientId
  }
]

resource opsServiceApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-ops'
  location: location
  tags: {
    'azd-service-name': 'ops-service'
  }
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${containerIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: containerEnvironment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: false
        targetPort: 8092
        transport: 'http'
        allowInsecure: false
      }
      registries: [
        {
          server: acr.properties.loginServer
          identity: containerIdentity.id
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'ops-service'
          image: imageTag == 'bootstrap' ? bootstrapImage : '${acr.properties.loginServer}/ops-service:${imageTag}'
          env: concat(commonEnv, [
            {
              name: 'AZURE_SQL_SERVER'
              value: sqlServer.properties.fullyQualifiedDomainName
            }
            {
              name: 'AZURE_SQL_DATABASE'
              value: sqlDatabase.name
            }
            {
              name: 'AZURE_SQL_MANAGED_IDENTITY_CLIENT_ID'
              value: containerIdentity.properties.clientId
            }
            {
              name: 'LibraryOps__SeedOnStartup'
              value: 'true'
            }
            {
              name: 'LibraryOps__MigrateOnStartup'
              value: 'true'
            }
            {
              name: 'LibraryOps__ApprovalTtlHours'
              value: '72'
            }
          ])
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
        rules: [
          {
            name: 'http-scale'
            http: {
              metadata: {
                concurrentRequests: '20'
              }
            }
          }
        ]
      }
    }
  }
}

resource policyMcpApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-policy'
  location: location
  tags: {
    'azd-service-name': 'policy-mcp'
  }
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${containerIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: containerEnvironment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: false
        targetPort: 8091
        transport: 'http'
        allowInsecure: false
      }
      registries: [
        {
          server: acr.properties.loginServer
          identity: containerIdentity.id
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'policy-mcp'
          image: imageTag == 'bootstrap' ? bootstrapImage : '${acr.properties.loginServer}/policy-mcp:${imageTag}'
          env: concat(commonEnv, [
            {
              name: 'POLICY_MCP_HOST'
              value: '0.0.0.0'
            }
            {
              name: 'POLICY_MCP_PORT'
              value: '8091'
            }
            {
              name: 'AZURE_AI_SEARCH_ENDPOINT'
              value: 'https://${search.name}.search.windows.net'
            }
            {
              name: 'AZURE_AI_SEARCH_INDEX'
              value: 'library-policy-sections'
            }
            {
              name: 'AZURE_OPENAI_ENDPOINT'
              value: 'https://${foundry.name}.services.ai.azure.com/'
            }
            {
              name: 'FOUNDRY_EMBEDDING_DEPLOYMENT'
              value: embeddingModelName
            }
          ])
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
        rules: [
          {
            name: 'http-scale'
            http: {
              metadata: {
                concurrentRequests: '20'
              }
            }
          }
        ]
      }
    }
  }
}

resource agentApiApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-agent'
  location: location
  tags: {
    'azd-service-name': 'agent-api'
  }
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${containerIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: containerEnvironment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8080
        transport: 'http'
        allowInsecure: false
      }
      registries: [
        {
          server: acr.properties.loginServer
          identity: containerIdentity.id
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'agent-api'
          image: imageTag == 'bootstrap' ? bootstrapImage : '${acr.properties.loginServer}/agent-api:${imageTag}'
          env: concat(commonEnv, [
            {
              name: 'AGENT_API_HOST'
              value: '0.0.0.0'
            }
            {
              name: 'AGENT_API_PORT'
              value: '8080'
            }
            {
              name: 'POLICY_MCP_URL'
              value: 'https://${policyMcpApp.properties.configuration.ingress.fqdn}/mcp'
            }
            {
              name: 'OPS_API_URL'
              value: 'https://${opsServiceApp.properties.configuration.ingress.fqdn}'
            }
            {
              name: 'OPS_MCP_URL'
              value: 'https://${opsServiceApp.properties.configuration.ingress.fqdn}/mcp'
            }
            {
              name: 'TOOL_TIMEOUT_SECONDS'
              value: '30'
            }
            {
              name: 'TOOL_MAX_RETRIES'
              value: '2'
            }
            {
              name: 'MAX_WORKFLOW_SECONDS'
              value: '150'
            }
            {
              name: 'FOUNDRY_PROJECT_ENDPOINT'
              value: 'https://${foundry.name}.services.ai.azure.com/api/projects/${foundryProject.name}'
            }
            {
              name: 'FOUNDRY_CHAT_MODEL'
              value: chatModelName
            }
            {
              name: 'FOUNDRY_POLICY_AGENT_NAME'
              value: 'library-policy-qa'
            }
            {
              name: 'FOUNDRY_EMBEDDING_DEPLOYMENT'
              value: embeddingModelName
            }
            {
              name: 'AZURE_AI_SEARCH_ENDPOINT'
              value: 'https://${search.name}.search.windows.net'
            }
            {
              name: 'AZURE_AI_SEARCH_INDEX'
              value: 'library-policy-sections'
            }
            {
              name: 'AZURE_CONTENT_SAFETY_ENDPOINT'
              value: 'https://${contentSafety.name}.cognitiveservices.azure.com'
            }
            {
              name: 'AZURE_STORAGE_ACCOUNT_URL'
              value: 'https://${storage.name}.blob.${environment().suffixes.storage}'
            }
            {
              name: 'AZURE_STORAGE_CHECKPOINT_CONTAINER'
              value: checkpointContainerName
            }
            {
              name: 'WEB_ORIGINS'
              value: 'https://${namePrefix}-web.${containerEnvironment.properties.defaultDomain}'
            }
          ])
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 1
        rules: [
          {
            name: 'http-scale'
            http: {
              metadata: {
                concurrentRequests: '20'
              }
            }
          }
        ]
      }
    }
  }
}

resource webApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-web'
  location: location
  tags: {
    'azd-service-name': 'web'
  }
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${containerIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: containerEnvironment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8080
        transport: 'http'
        allowInsecure: false
      }
      registries: [
        {
          server: acr.properties.loginServer
          identity: containerIdentity.id
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: imageTag == 'bootstrap' ? bootstrapImage : '${acr.properties.loginServer}/web:${imageTag}'
          env: [
            {
              name: 'AGENT_API_UPSTREAM'
              value: 'https://${agentApiApp.properties.configuration.ingress.fqdn}'
            }
          ]
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
        rules: [
          {
            name: 'http-scale'
            http: {
              metadata: {
                concurrentRequests: '50'
              }
            }
          }
        ]
      }
    }
  }
}

// ----------------------------------------------------------------------------- RBAC (least privilege)
resource identityAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, containerIdentity.id, acrPullRole)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
    principalId: containerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource identityBlobData 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storage.id, containerIdentity.id, blobDataContributorRole)
  scope: storage
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', blobDataContributorRole)
    principalId: containerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource identitySearchReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, containerIdentity.id, searchIndexDataReaderRole)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchIndexDataReaderRole)
    principalId: containerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource foundryIdentitySearchReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, foundry.id, searchIndexDataReaderRole)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchIndexDataReaderRole)
    principalId: foundry.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource projectIdentitySearchReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, foundryProject.id, searchIndexDataReaderRole)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchIndexDataReaderRole)
    principalId: foundryProject.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource foundryIdentitySearchContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, foundry.id, searchServiceContributorRole)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchServiceContributorRole)
    principalId: foundry.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource projectIdentitySearchContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, foundryProject.id, searchServiceContributorRole)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchServiceContributorRole)
    principalId: foundryProject.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource identityFoundryUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, containerIdentity.id, foundryUserRole)
  scope: foundry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryUserRole)
    principalId: containerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Operator/data-plane roles needed by the deployment path:
// - Search Service Contributor + Search Index Data Contributor: create/update the index and upload documents.
// - Foundry Project Manager: create/update the policy prompt agent and read project connections.
// These assignments target the Entra admin/operator identity from deployment parameters.
resource operatorSearchServiceContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, entraAdminObjectId, searchServiceContributorRole)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchServiceContributorRole)
    principalId: entraAdminObjectId
    principalType: entraAdminPrincipalType
  }
}

resource operatorSearchIndexDataContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, entraAdminObjectId, searchIndexDataContributorRole)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchIndexDataContributorRole)
    principalId: entraAdminObjectId
    principalType: entraAdminPrincipalType
  }
}

resource operatorFoundryProjectManager 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, entraAdminObjectId, foundryProjectManagerRole)
  scope: foundry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryProjectManagerRole)
    principalId: entraAdminObjectId
    principalType: entraAdminPrincipalType
  }
}

// Prompt Shields data-plane access: Cognitive Services User scoped to the Content Safety account
// (the container identity authenticates with Microsoft Entra ID; local auth is disabled).
resource identityContentSafetyUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(contentSafety.id, containerIdentity.id, cognitiveServicesUserRole)
  scope: contentSafety
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesUserRole)
    principalId: containerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource identityMetricsPublisher 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(appInsights.id, containerIdentity.id, monitoringMetricsPublisherRole)
  scope: appInsights
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', monitoringMetricsPublisherRole)
    principalId: containerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// ----------------------------------------------------------------------------- budget
resource budget 'Microsoft.Consumption/budgets@2023-05-01' = if (length(budgetAlertEmails) > 0) {
  name: 'loa-monthly-budget'
  properties: {
    category: 'Cost'
    amount: budgetAmountUsd
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: '2026-12-01'
    }
    notifications: {
      actual50: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 50
        contactEmails: budgetAlertEmails
        thresholdType: 'Actual'
      }
      forecast100: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 100
        contactEmails: budgetAlertEmails
        thresholdType: 'Forecasted'
      }
    }
  }
}

// ----------------------------------------------------------------------------- outputs
output AZURE_LOCATION string = location
output AZURE_RESOURCE_GROUP string = resourceGroup().name
output containerIdentityClientId string = containerIdentity.properties.clientId
output containerIdentityName string = containerIdentity.name
output containerRegistryLoginServer string = acr.properties.loginServer
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = acr.properties.loginServer
output foundryProjectEndpoint string = 'https://${foundry.name}.services.ai.azure.com/api/projects/${foundryProject.name}'
output foundryAccountEndpoint string = 'https://${foundry.name}.services.ai.azure.com/'
output foundryAccountName string = foundry.name
output foundryProjectName string = foundryProject.name
output foundrySearchConnectionId string = foundrySearchConnection.id
output foundrySearchConnectionName string = foundrySearchConnection.name
output searchName string = search.name
output searchEndpoint string = 'https://${search.name}.search.windows.net'
output contentSafetyEndpoint string = 'https://${contentSafety.name}.cognitiveservices.azure.com'
output storageAccountUrl string = 'https://${storage.name}.blob.${environment().suffixes.storage}'
output azureSqlServer string = sqlServer.properties.fullyQualifiedDomainName
output azureSqlDatabase string = sqlDatabase.name
output webUrl string = 'https://${webApp.properties.configuration.ingress.fqdn}'
output agentApiUrl string = 'https://${agentApiApp.properties.configuration.ingress.fqdn}'
output opsServiceInternalUrl string = 'https://${opsServiceApp.properties.configuration.ingress.fqdn}'
output policyMcpInternalUrl string = 'https://${policyMcpApp.properties.configuration.ingress.fqdn}/mcp'
