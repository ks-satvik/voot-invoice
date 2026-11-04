# Azure deployment

`main.bicep` provisions the API and worker as separate Azure Container Apps, a frontend Container App, PostgreSQL Flexible Server, private Blob containers and queues, Document Intelligence, Azure OpenAI, Key Vault, a managed identity, and Log Analytics.

The GitHub deployment workflow uses OIDC, runs `what-if` on every manual invocation, and deploys only when the operator explicitly sets `deploy=true`. Configure the `azure-production` GitHub environment with:

- Secrets: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `POSTGRES_ADMIN_PASSWORD`, `VOOT_SECRET_KEY`.
- Variables: `AZURE_RESOURCE_GROUP`, `API_IMAGE`, `FRONTEND_IMAGE`.

The federated Azure identity needs resource-group Contributor access. Images must already exist in a registry readable by Container Apps. Review the `what-if` output and expected Azure cost before approval. This repository does not deploy automatically.

For a local syntax check:

```bash
az bicep build --file infrastructure/main.bicep
```

Production hardening should replace the Azure-services PostgreSQL firewall rule with private endpoints/VNet integration where the selected subscription and region support the complete topology.
