# GovPermit on Azure | Stage-by-stage deployment

Use synthetic data in a dedicated subscription. The green CI checks cover the code and package. Live Azure deployment, identity, security and recovery tests require your environment. The procedures below create billable resources. A merge into main runs CI only.

## Pipeline map

| GitHub Actions workflow | Trigger | Stages and exit criteria |
| --- | --- | --- |
| [Validate Azure DR](../.github/workflows/validate.yml) | Push, PR and release | Terraform formatting, Python policy and rollout tests, shell syntax, provider validation for both roots, full-history secret scan, IaC scan and redacted report |
| [Azure DR rollout](../.github/workflows/deploy.yml) | Manual from main | Validation → environment review → preflight → OIDC → locked state → plan → deletion and security gates → saved-plan apply → backup reconciliation → origin guard at edge → live smoke tests |
| [GovPermit CI](../.github/workflows/app-ci.yml) | Push, PR and release | Critical dependency scan → pinned install → TypeScript build → SQLite suite → PostgreSQL suite → Chromium two-user journey and restart → Linux wheel bundle → offline install and retest → frontend SBOM → SHA-256 artifact |
| [GovPermit release](../.github/workflows/app-release.yml) | Manual from main | Revalidate source and build one release → publish by digest → secondary approval and rolling promotion → primary approval and rolling promotion → Front Door digest check. Rollback uses an existing verified package. |

Infrastructure and application releases share a concurrency group. Finish one run before starting the next. GitHub can replace a pending run when another is queued. A required reviewer must be configured in GitHub's environment settings for approvals to be enforced.

## Stage 0 · Inventory and boundaries

1. In GitHub select **Actions** and verify both CI workflows are enabled and successful on the intended main commit. Protect main and require pull request review for application, deployment and Terraform changes.
2. If Jenkins created resources, follow [state migration](MIGRATION.md) first. Preserve existing configuration and skip creation of conflicting resources. Never allow both systems to manage the same state.
3. Confirm East US 2 and Central US quotas, the PG_Standard_D2s_v3 SKU, Azure SQL Business Critical, App Gateway, Front Door Premium, private routing, outbound access and budget. This option retains Azure SQL for the original lab and also provisions PostgreSQL 16 for GovPermit. Only PostgreSQL holds GovPermit data.
4. Reserve the default prefix kt-lab or use the same alternate value in bootstrap, LAB_OPTIONS and LAB_PREFIX. The app requires two or more Ubuntu 24.04 x64 application VMs per region. A pre-existing VMSS model update alone will not install new cloud-init files on existing hosts. Plan a controlled rolling reimage or rebuild with backups, one instance at a time. Verify the installer and unit before promotion. Never bypass the deletion gate.

## Stage 1 · GitHub environments and Azure identities

1. In **GitHub → Settings → Environments**, create the four environments below. Restrict each to main. Set named reviewers on all deployment environments, especially primary, and require independent approval.
2. In **Microsoft Entra ID → App registrations** create four dedicated GitHub deployment applications. For each, under **Certificates & secrets → Federated credentials**, add GitHub Actions, organization kantinstephane10, repository 3-Tier-app-DR-active-passive-webapp-azure, type Environment and its exact environment name. Use audience `api://AzureADTokenExchange`. The subject ends with `:environment:ENVIRONMENT_NAME`.
3. In each GitHub environment set AZURE_CLIENT_ID to its application client ID. Set AZURE_SUBSCRIPTION_ID and AZURE_TENANT_ID at repository level or in all four environments. Record the **enterprise application object IDs** for bootstrap. No client secret is needed for pipeline sign-in.

| Environment | Identity purpose | Azure access granted by setup |
| --- | --- | --- |
| azure-lab | Infrastructure rollout | Contributor on workload groups, data access to the workload state container |
| govpermit-publish | Publish and recover artifacts | Release storage blob contributor |
| govpermit-secondary | First regional rollout | Blob contributor and VM Contributor in the secondary group |
| govpermit-primary | Final regional rollout | Blob contributor and VM Contributor in the primary group |

VM Run Command executes privileged code. Restrict deployment identities, storage writers and workflow changes accordingly. The runtime identity gets blob read and vault secret read. Restrict its vault to this application.

## Stage 2 · Bootstrap once as an operator

Follow [README sections 1 and 2](../README.md#2-prepare-azure-once) through setup-state.sh. Before invoking bootstrap.sh, set the optional application input. The operator needs role-assignment privileges and blob data access on the global group for the release container. For a new subscription, run the base bootstrap first if needed to create the group, then assign the operator Storage Blob Data Contributor there before the second run.

```bash
export TF_VAR_app_release='{"suffix":"replace123","publisher":"PUBLISHER-SP-OBJECT-ID","secondary":"SECONDARY-SP-OBJECT-ID","primary":"PRIMARY-SP-OBJECT-ID"}'
bash scripts/bootstrap.sh
terraform -chdir=bootstrap output -raw govpermit_options
```

Replace all placeholders. The unique suffix must be 5–14 lowercase letters or digits. Preserve this input on every subsequent bootstrap. Review the plan before typing BOOTSTRAP. The operator should see a ZRS release account, private releases container, application identity, dedicated vault and role grants.

1. Merge the output JSON into the **azure-lab** variable LAB_OPTIONS. Preserve any existing options. The nested govpermit object has account, vault and identity_id fields. Never put secrets in LAB_OPTIONS.
2. Fill in all remaining [infrastructure variables](../README.md#3-add-github-environment-variables). Set **azure-lab → Environment secrets → PG_ADMIN_PASSWORD** to a generated PostgreSQL administrator password. Save it in an approved operator vault. The Terraform write-only argument uses an ephemeral variable. Increment pg_password_version for an intentional change.
3. Set repository variables RELEASE_ACCOUNT to the release storage account name and LAB_PREFIX to the configured prefix. The release account and state account must be different. Use a network path that permits authenticated runner and VM access.

## Stages 3–6 · Build infrastructure

For **each row in order**, open **Actions → Azure DR rollout → Run workflow → main**.

1. Select PLAN and the rollout name. Leave confirmation blank. Approve the environment after verifying the commit. Inspect the plan, security report, names and costs.
2. Run again with APPLY and the exact confirmation. The run creates a fresh plan, checks its digest and applies it within that job. The preview run and the apply run are separate. A policy failure stops the run.
3. Open each job log and verify the expected result before advancing. For unexpected creates, replacements or missing state stop and check the subscription, blob and migrated addresses.

| Stage | Rollout | Confirmation | Verify in Azure |
| --- | --- | --- | --- |
| 3 | foundation | APPLY-foundation | Primary network, NSGs, NAT and optional Bastion. Confirm egress for package installation. |
| 4 | primary | APPLY-primary | Primary web and app VMSS, gateways, backup, SQL and private PostgreSQL writer. Check the demo response and private DNS. |
| 5 | dr | APPLY-dr | Peering, standby regional stack, SQL failover group and PostgreSQL replica. Verify replication and writer connectivity from both regions. |
| 6 | edge | APPLY-edge | Front Door priorities, WAF, nginx origin guard, HTTPS and routing smoke tests. Record the exact Front Door URL and writer FQDN. |

The installer waits for the first release by leaving the original demonstration running. Keep edge selected on future complete infrastructure runs. Use BACKUP_RECONCILE with BACKUP_RECONCILE-edge after scale-out. Verify actual recovery points. SMOKE_TEST checks HTTP routing; it cannot establish successful user authentication.

## Stage 7 · Configure the application and database

1. From a private Linux operator host that resolves the writer FQDN and can reach it on TCP 5432, check out the approved repository. Use Python 3.12 and a trusted CA bundle. Run the following with the database operator password and a **separate** generated runtime password of at least 24 URL-safe characters. Save the runtime password securely.

```bash
cd govpermit
python3.12 -m venv .venv
.venv/bin/pip install --only-binary=:all: -r requirements.lock
.venv/bin/python -m backend.provision
```

2. The script initializes tables and grants gp_runtime application permissions. Run once. For later schema changes use a reviewed backward-compatible migration and backup before deploying. The runtime process does not perform DDL.
3. In Entra create a separate **Web** application for GovPermit users. Set its redirect URI to `https://YOUR-HOST/api/callback` and the sign-out return URI to `https://YOUR-HOST/`. Create app roles with values **Resident** and **Reviewer**, restrict assignment, and assign distinct test identities. Require staff MFA. Every user must have exactly one permit role. This single-tenant implementation requires assigned accounts for residents too.
4. Create a confidential web client credential. In the dedicated Azure Key Vault create **govpermit-runtime** as one JSON secret. Use the writer FQDN, verified HTTPS origin without trailing slash and the user-facing app registration. Keep values free of single quotes and line breaks. The operator needs permission to write the secret. Never copy this value into Git or workflow logs.

```json
{
  "GOV_DSN": "postgresql://gp_runtime:URL_SAFE_PASSWORD@WRITER_FQDN:5432/govpermit",
  "GOV_URL": "https://YOUR-HOST",
  "GOV_TENANT": "DIRECTORY-ID",
  "GOV_CLIENT": "WEB-APPLICATION-CLIENT-ID",
  "GOV_CLIENT_SECRET": "WEB-APPLICATION-SECRET-VALUE"
}
```

5. Set GitHub repository variable GOV_URL to the same HTTPS origin. Verify the attached user-assigned identity can read the vault and blob container, and that both regions resolve the writer. No real resident information is needed.

## Stage 8 · Build, publish and promote

1. Choose **Actions → GovPermit release → Run workflow → main**. Enter RELEASE and leave previous_digest blank. The build and infrastructure validation must pass first. Check the source revision and dependency results. The release archive contains the React build, Python code, pinned binary wheels, revision and frontend CycloneDX inventory.
2. Approve **govpermit-publish**. Copy the SHA-256 from the job summary into the change record. The publish job checks the downloaded artifact and writes a digest-named blob. No rebuild occurs between regions.
3. Approve **govpermit-secondary**. The promoter checks fleet size and sends Azure VM Run Command to one instance at a time. Each instance verifies the digest, installs offline, obtains runtime configuration via managed identity and verifies database-backed readiness. Confirm every VM reports the expected digest. The secondary pointer is used for future scale-outs.
4. Approve **govpermit-primary** only when the standby is healthy. Primary uses the identical digest. The job checks the public /api/health response through Front Door. Never launch infrastructure changes during promotion.
5. Sign in as a resident and submit [the sample](../govpermit/examples/project.txt). Use a separate reviewer browser session to open the case, start review, record a note and approve. Refresh the resident view, confirm the update, download the training PDF and check its reference. Verify another resident cannot read the case.
6. Record both region pointers, VM results, the public digest, error rates, latency, backup health and replica lag. Retain the previous release. The cloud-init installer runs on new VMs. Updating a pointer does not automatically refresh existing hosts.

## Stage 9 · Recovery

- **Failed deployment.** If an earlier release pointer exists, promotion attempts to restore that region's prior digest on every reachable host. Inspect any manual recovery warnings. A first release has no previous application package. Verify every host on partial failure. Cancellation can interrupt recovery.
- **Manual rollback.** Run GovPermit release on main with ROLLBACK and the exact previous SHA-256 in previous_digest. Approve publication verification, secondary and primary. This restores application code only. Test schema compatibility first.
- **Region outage.** Follow [the drill](FAILOVER.md). Front Door traffic movement does not promote the PostgreSQL replica. Fence writes, verify replica lag, perform a controlled database promotion, update the vault DSN and activate a fresh approved release to reload configuration. Avoid running Terraform against a promoted topology until you reconcile the state. If a region is down, use the incident procedure on surviving hosts rather than the normal two-region release gate.
- **Release boundary.** This is a lab with production-style controls. The Azure profile keeps attachments and updates in PostgreSQL and uses selectable-text PDF extraction. AWS email and OCR workers are not started. The original HTTP origin path needs end-to-end TLS, and staff share the public sign-in endpoint with role enforcement. Require private staff ingress if mandated, malware inspection, credential rotation, monitoring, accessibility and load tests, regional resilience for vault and release storage, backup restoration and measured RTO/RPO before real use.
