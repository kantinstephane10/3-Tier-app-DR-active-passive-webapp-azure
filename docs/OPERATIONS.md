# Retire a lab or recover an outage

These are independent operations. **Never destroy the lab to simulate a disaster.** Retirement removes PostgreSQL and the secondary infrastructure required for recovery. For a drill, retain the environment and follow an approved isolation plan.

## Configure once

Create GitHub environments **azure-retire** and **azure-recovery** under Settings → Environments. Restrict each to main, configure independent required reviewers and prevent self-review. Configure a dedicated Entra federated identity for each environment as in [deployment](DEPLOYMENT.md). Set AZURE_CLIENT_ID, AZURE_TENANT_ID and AZURE_SUBSCRIPTION_ID. Use the same subscription and prefix as production. Both workflows share the deployment lock. Freeze routine releases and infrastructure changes for the duration of either operation, including gaps between runs.

- **azure-retire** needs workload group Contributor and Storage Blob Data Contributor on the tfstate container. Copy STATE_ACCOUNT, UNIQUE_SUFFIX, SSH_PUBLIC_KEY, LAB_OPTIONS and the PG_ADMIN_PASSWORD secret from azure-lab. Do not grant access to the bootstrap container.
- **azure-recovery** needs Backup Operator on the primary vault, read access to Front Door and the secondary database, and permissions for restore, staging storage, network joins, VM creation and Run Command in the secondary group. For the isolated lab use Contributor on that secondary group. No Terraform state or package publisher access is needed. Set LAB_PREFIX (default kt-lab), UNIQUE_SUFFIX, RESTORE_STORAGE (account name) and RECOVERY_DIGEST (64 lowercase hex characters of the backed-up release). Prepare a dedicated Standard LRS staging storage account in the secondary group, Central US, with anonymous blob access disabled. Ensure Azure Backup can access it. Protect the staging data as production secrets.

## Retire Azure workload

1. Stop writes. Independently export PostgreSQL, test the restore outside the target groups and preserve required keys, attachments, logs and configuration. The VM vault does not contain the managed database. Review any active recovery VMs and custom DNS delegation. Do not proceed while serving recovered traffic.
2. Open Actions → Retire Azure workload → Run workflow → main. Choose PREVIEW, the last deployed stage and a scope. Leave confirmation and token empty.
   - KEEP_VAULT targets the workload network, gateways, Bastion, VMSS, global edge, configured public DNS and PostgreSQL including replicas and private DNS. It leaves the backup vault and policy. Review retained backup charges and protection status. This targeted operation is a retirement exception. Check the remaining state afterward.
   - ALL_WORKLOAD uses a full destroy plan for the workload state including vault and policy. Use only after approved retention handling. Protected items, dependencies, retention locks and soft-deleted items can prevent cleanup. The workflow checks for backup items and never purges them or disables protection policies.
3. Inspect the proposed IDs and subscription in the workflow summary. Copy the review token. It binds the deletion list, scope, state account and commit. Confirm every resource belongs to this lab. Reviewers should independently check the preview and data export.
4. Repeat with DESTROY, identical scope and stage, the token and the exact phrase **DESTROY kt-lab KEEP_VAULT DATA-EXPORTED** or **DESTROY kt-lab ALL_WORKLOAD DATA-EXPORTED**. Substitute your prefix. Approve the protected job. It recomputes and checks the deletion list and applies the saved plan. If interrupted, inventory Azure and rerun PREVIEW. Never blindly retry.
5. Check the final state list and Azure inventory. Terraform cannot remove manually restored VMs, disks, staging storage, backup snapshots in external groups or unrelated services. A partial destroy may leave charges.

### Optional final decommission

Only after ALL_WORKLOAD and an empty workload state, inventory each group including manually created resources. Keep bootstrap intact while retaining the vault. If permanently retiring the project, separately remove approved recovery resources after data retention review. Use the original bootstrap operator and the original TF_VAR_subscription_id, TF_VAR_service_principal_object_id, TF_VAR_prefix and TF_VAR_app_release values. Work on a restricted machine. Review the entire plan before applying. This removes the groups, release storage, runtime vault, identity and role assignments. Do not proceed if the groups contain anything shared.

```bash
umask 077
terraform -chdir=bootstrap init -lockfile=readonly -backend-config="storage_account_name=$STATE_ACCOUNT" -backend-config=container_name=bootstrap -backend-config=key=bootstrap.tfstate
terraform -chdir=bootstrap plan -destroy -out=retirement.tfplan
terraform -chdir=bootstrap show retirement.tfplan
```

After independent approval only, run `terraform -chdir=bootstrap apply retirement.tfplan`. Securely remove the local plan. Archive both state histories securely. The state account in rg-azure-dr-tfstate is independent. Retire it last only if dedicated and no longer needed. Remove dedicated federated credentials and GitHub environment access separately. Check Cost Management for residual resources.

## Recover Central US from Azure Backup

Use the [incident checklist](FAILOVER.md) for fencing, database decisions, validation and failback. This workflow automates disk restoration and the private rebuild. It never publishes application packages, promotes a database or switches traffic.

1. Open Actions → Recover Central US from Azure Backup → Run workflow → main → INVENTORY. Leave manifest as {}. Match secondary point IDs and UTC timestamps in logs to primary VM tiers and a verified release. Use the original same-subscription vault and distinct VM friendly names. Require post-release backups including the Front Door guard and valid runtime credentials.
2. After incident approval, isolate primary writers, keep the secondary origin disabled and suspend deployments. Run RESTORE_DISKS with confirmation **RESTORE_DISKS kt-lab PRIMARY-FENCED** and a JSON manifest like the following. Replace every placeholder. Use only the slots needed for this run.

```json
{"app1":{"vm":"app-vm-one","point":"123"},"app2":{"vm":"app-vm-two","point":"124"},"web1":{"vm":"web-vm-one","point":"125"},"web2":{"vm":"web-vm-two","point":"126"}}
```

3. Submission is asynchronous. In Recovery Services vault → Backup Jobs → Secondary Region wait for every restore to complete. Match each job to its restored OS disk and verify the disk provenance, security type and release manually. Never attach unknown disks. Review replica lag, approve any data loss, promote the existing standby and verify it is the sole writable PostgreSQL server. This automation assumes its existing standby name and port 5432 remain valid.
4. Set RECOVERY_DIGEST from the backed-up release. Run REBUILD with **REBUILD kt-lab PRIMARY-FENCED** and the actual disk names. Only OS-only Standard security Linux hosts matching this repository are supported. Specialized disks must support the selected VM size. Use the manual runbook for zonal placement, different security settings, extra disks or changed credentials.

```json
{"app1":"restored-app-os-1","app2":"restored-app-os-2","web1":"restored-web-os-1","web2":"restored-web-os-2"}
```

5. The job creates private standalone hosts in app-first order, changes only the database hostname in the recovered runtime file, rewrites nginx upstreams, checks the release digest and joins healthy NICs to the private LB and Application Gateway pools. It relies on the restored credentials. Review logs, reattach required managed identities and reconcile secrets before cutover. A partial failure leaves resources for diagnosis. Existing names block replacement. Resume only missing slots, or complete the existing VM manually.
6. Follow the [cutover and failback checks](FAILOVER.md). Confirm both tiers, application access, backups and single-writer status before switching Front Door manually. Keep Terraform paused until recovery drift is reconciled.
