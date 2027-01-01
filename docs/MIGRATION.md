# Migrate an existing Jenkins deployment

1. Disable old jobs and confirm no Terraform or maintenance process is active. Keep an encrypted offline backup of both old files under /var/lib/jenkins/terraform-state/kt-lab. Record the lineage, serial and resource list privately. Locate the actual files first if a different workspace was used.
2. Keep the existing deployment identity when possible and add the GitHub environment federated credential. Install the state storage using README steps 1 and 2, **omitting scripts/bootstrap.sh**. If changing principals, arrange scoped access through an administrator and review any proposed role replacement separately. The Terraform moved block preserves the original role assignment address when the principal is unchanged.
3. Sign in as the operator on a trusted host with access to the old state and the new backend. Verify each destination blob is absent. Stop on any conflict. With a fresh checkout, copy each old state to the default local state path for its root. These files are ignored by Git. Do not commit, upload or print them.

```bash
set -euo pipefail
umask 077
old=/var/lib/jenkins/terraform-state/kt-lab
for spec in 'bootstrap bootstrap bootstrap.tfstate' 'environments/lab tfstate infrastructure.tfstate'; do
  read -r root container key <<< "$spec"
  test -s "$old/$key"
  test ! -e "$root/terraform.tfstate"
  test ! -d "$root/.terraform"
  exists=$(az storage blob exists --auth-mode login --account-name "$STATE_ACCOUNT" --container-name "$container" --name "$key" --query exists -o tsv)
  [[ "$exists" == false ]]
  cp "$old/$key" "$root/terraform.tfstate"
  terraform -chdir="$root" init -migrate-state -lockfile=readonly \
    -backend-config="storage_account_name=$STATE_ACCOUNT" \
    -backend-config="container_name=$container" -backend-config="key=$key"
  terraform -chdir="$root" state list
done
```

4. Answer migration prompts only for the verified empty destinations. Skip a root only if it never existed. Compare the remote resource lists against the original inventory and confirm lineage. Securely retire temporary copies after verification. The hosted runners never need access to this host.
5. Set the original GitHub environment values, run PLAN at the last deployed stage and check for drift. Resolve unexpected creates, role changes, deletes or replacements before allowing APPLY. Keep the previous automation disabled and retire its long-lived credentials once migration is verified.

## PostgreSQL-only configuration

New deployments need no SQL Server administrator settings. For existing environments, retain your current state and run PLAN at the latest deployed stage. Check the PostgreSQL writer, replica, data and backups. This change does not copy legacy Azure SQL records. If any legacy database, endpoint, subnet or DNS resource is still in state, the deletion gate will block APPLY. Stop and arrange a separately approved migration or retention plan with the database owner. Preserve backups, validate any required data transfer and review dependencies before retiring resources. Never bypass the deletion gate.
