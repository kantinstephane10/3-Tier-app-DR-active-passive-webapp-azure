# Azure three-tier application · Active/passive disaster recovery

[![Validate Azure DR](https://github.com/kantinstephane10/3-Tier-app-DR-active-passive-webapp-azure/actions/workflows/validate.yml/badge.svg)](https://github.com/kantinstephane10/3-Tier-app-DR-active-passive-webapp-azure/actions/workflows/validate.yml)

East US 2 runs the only web and application scale sets. Central US keeps network, empty gateway and load balancer pools, and database replication ready. The right-hand servers in the diagram show the **post-restore** state. Only an incident operator restores servers from Azure Backup. The Central US Front Door origin stays disabled until the restored stack passes checks. See the [restore procedure](docs/FAILOVER.md).

![Regional architecture](docs/architecture.gif)

**GitHub Actions is the only CI/CD engine.** Pushes and pull requests validate code. Only a manual rollout from main can make Azure changes. This is a billable lab. Review [application scope](docs/APP-SCOPE.md) and [limitations](docs/SECURITY-AND-LIMITATIONS.md). PostgreSQL 16 is the only Azure database. The original diagram’s database icons now represent a private PostgreSQL writer and an asynchronous read replica. Promotion is manual.

## GovPermit · application and infrastructure delivery

[**Follow the complete stage-by-stage deployment guide**](docs/DEPLOYMENT.md) for identity setup, infrastructure, PostgreSQL, release approvals, primary-only rollout and rollback. The sections below cover the base infrastructure lab. For GovPermit, include the optional bootstrap settings **before** deploying the primary VMs.

[Application source](govpermit/) · [Application CI](.github/workflows/app-ci.yml) · [Application release](.github/workflows/app-release.yml) · [Infrastructure validation](.github/workflows/validate.yml) · [Infrastructure rollout](.github/workflows/deploy.yml)

![GovPermit resident dashboard](govpermit/docs/dashboard.png)

## Operations

[Retire infrastructure or recover Central US from Azure Backup](docs/OPERATIONS.md) · [Retirement workflow](.github/workflows/retire.yml) · [Recovery workflow](.github/workflows/recover.yml)

## Existing deployment

**Stop before running bootstrap or APPLY.** Follow [the state migration guide](docs/MIGRATION.md) if the old pipeline already created infrastructure. Keep the original prefix, suffix, SSH key and deployment options. Never start an existing environment with empty state.

## New installation

### 1. Connect GitHub to Azure

Use a dedicated subscription or lab resource groups. In Microsoft Entra ID create an app registration and its enterprise application. Add a federated credential for GitHub Actions with the following values.

| Field | Value |
| --- | --- |
| Organization | kantinstephane10 |
| Repository | 3-Tier-app-DR-active-passive-webapp-azure |
| Entity type | Environment |
| Environment | azure-lab |
| Subject | `repo:kantinstephane10/3-Tier-app-DR-active-passive-webapp-azure:environment:azure-lab` |
| Audience | `api://AzureADTokenExchange` |

In GitHub, open **Settings → Environments → New environment** and create **azure-lab**. Restrict deployments to main, add required reviewers, and prevent self-review when available. Protect main and require the validation jobs. No client secret, publish profile or SSH private key is needed.

### 2. Prepare Azure once

Use Bash from a current checkout, with Azure CLI, Terraform 1.12.2 and Python 3. Sign in as an operator who can register providers, create groups, read the enterprise application and grant roles. Pick a globally unique, dedicated lowercase storage account. Run from the repository root.

```bash
export AZURE_SUBSCRIPTION_ID='replace-with-subscription-id'
export AZURE_CLIENT_ID='replace-with-application-client-id'
export STATE_ACCOUNT='replacewithuniquename'
az account set --subscription "$AZURE_SUBSCRIPTION_ID"
bash scripts/register-providers.sh
bash scripts/setup-state.sh
bash scripts/bootstrap.sh
```

The state helper enables blob versioning and 30-day soft deletion, creates two private containers and grants the runner blob data access only on tfstate. The operator owns bootstrap. Wait for role propagation if initialization returns 403. Bootstrap creates three resource groups and grants the workload principal Contributor on those groups. Check name availability, quota, VM sizes, regional PostgreSQL SKU availability before rollout. GitHub-hosted runners must be able to reach the state endpoint. Use a dedicated private runner and change the rollout runner if storage is private-only.

### 3. Add GitHub environment variables

Under **Settings → Environments → azure-lab → Environment variables**, enter these values.

| Variable | Value |
| --- | --- |
| AZURE_CLIENT_ID | Application client ID used above |
| AZURE_TENANT_ID | Directory ID |
| AZURE_SUBSCRIPTION_ID | Subscription ID used above |
| STATE_ACCOUNT | Storage account name from setup |
| UNIQUE_SUFFIX | Stable 3–12 lowercase letters or digits for globally unique resources |
| SSH_PUBLIC_KEY | One complete OpenSSH public key, preferably RSA 3072 |
| LAB_OPTIONS | Optional JSON object. See [example](environments/lab/options.example.json). Defaults come from variables.tf. |

Set **PG_ADMIN_PASSWORD** under **azure-lab → Environment secrets** before planning primary, dr or edge. Remove obsolete sql_sku and sql_zone_redundant keys from LAB_OPTIONS. Existing deployments must review [migration](docs/MIGRATION.md) before applying.

Use the default prefix kt-lab unless you also set TF_VAR_prefix for the operator bootstrap to the same prefix. The example is optional. These values are configuration, never put passwords or private keys in them.

### 4. Release one stage at a time

Go to **Actions → Azure DR rollout → Run workflow**. Select **main**, select **PLAN** and leave confirmation blank. Review the plan and reports. Then run **APPLY** with the matching confirmation. APPLY always creates a new plan, checks it and applies that exact saved file within the same job. The earlier PLAN run is for preview. No saved plan or state is transferred as a GitHub artifact.

| Order | Rollout | Confirmation | Expected change |
| --- | --- | --- | --- |
| 1 | foundation | APPLY-foundation | Primary networking and optional Bastion |
| 2 | primary | APPLY-primary | Primary compute, PostgreSQL, gateway and backup |
| 3 | dr | APPLY-dr | Recovery network, empty ingress and internal LB, database replication only |
| 4 | edge | APPLY-edge | Front Door, origin restrictions and optional DNS |

Keep the latest deployed stage selected. A lower stage can propose deletions, which are blocked. Changes to VM templates may require a controlled instance upgrade. Review [failover and recovery](docs/FAILOVER.md) before drills. For a custom domain, set dns_zone_name and dns_host_label, arrange registrar delegation and allow time for DNS and certificate validation.

- **SMOKE_TEST** checks deployed regional web-to-app paths and Front Door when present. It requires at least primary and runs VM commands.
- **BACKUP_RECONCILE** requires confirmation such as BACKUP_RECONCILE-dr. Run after autoscale events and verify recovery points. Reconciliation is not scheduled automatically.
- **Cleanup** requires a separate operator-reviewed removal process. Use the separate [retirement workflow](docs/OPERATIONS.md) after data export. Review protected backups and preserve both state files until cleanup is verified.

See [security and troubleshooting](docs/PIPELINE-SECURITY.md). Passing CI does not demonstrate Azure authorization, a successful deployment or a working failover.
