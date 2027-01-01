#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ ${GITHUB_REF:-} == refs/heads/main ]] || exit 1
case "$ROLLOUT" in foundation|primary|dr|edge) ;; *) exit 1 ;; esac
case "$OPERATION" in
  PLAN|SMOKE_TEST) ;;
  APPLY|BACKUP_RECONCILE)
    [[ ${CONFIRMATION:-} == "$OPERATION-$ROLLOUT" ]] || { echo 'Confirmation mismatch'; exit 1; } ;;
  *) exit 1 ;;
esac
for name in ARM_CLIENT_ID ARM_TENANT_ID ARM_SUBSCRIPTION_ID STATE_ACCOUNT TF_VAR_unique_suffix TF_VAR_ssh_public_key TF_VAR_sql_admin_login TF_VAR_sql_admin_object_id; do
  [[ -n ${!name:-} ]] || { echo "Missing setting $name"; exit 1; }
done
[[ "$STATE_ACCOUNT" =~ ^[a-z0-9]{3,24}$ ]] || exit 1
[[ "$TF_VAR_unique_suffix" =~ ^[a-z0-9]{3,12}$ ]] || exit 1
[[ "$TF_VAR_ssh_public_key" == "ssh-rsa "* || "$TF_VAR_ssh_public_key" == "ssh-ed25519 "* ]] || exit 1
[[ $1 == preflight ]] && exit 0
[[ $1 == run ]]
export TF_VAR_subscription_id="$ARM_SUBSCRIPTION_ID" TF_VAR_tenant_id="$ARM_TENANT_ID"
root=environments/lab
tf() { terraform -chdir="$root" "$@"; }
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"; rm -f "$root/plan.json"' EXIT
python3 - "$tmp/options.tfvars.json" <<'PY'
import json, os, sys
options = json.loads(os.getenv('LAB_OPTIONS') or '{}')
allowed = {'pg_password_version','govpermit','prefix','vm_size','standby_vm_size','sql_sku','sql_zone_redundant','enable_bastion','enable_nat','dns_zone_name','dns_host_label','tags'}
if isinstance(options,dict) and options.get('govpermit') and not os.getenv('TF_VAR_pg_admin_password'):
    raise SystemExit('Set environment secret PG_ADMIN_PASSWORD.')
if not isinstance(options,dict) or set(options)-allowed:
    raise SystemExit('Unexpected LAB_OPTIONS. See README.')
with open(sys.argv[1], 'w') as output:
    json.dump(options, output)
PY
tf init -input=false -lockfile=readonly -backend-config="storage_account_name=$STATE_ACCOUNT" -backend-config=container_name=tfstate -backend-config=key=infrastructure.tfstate
tf validate
if [[ $OPERATION == PLAN || $OPERATION == APPLY ]]; then
  tf plan -lock-timeout=5m -input=false -var-file="$tmp/options.tfvars.json" -var="stage=$ROLLOUT" -out="$tmp/change.tfplan"
  sha256sum "$tmp/change.tfplan" > "$tmp/sum"
  tf show -json "$tmp/change.tfplan" > "$root/plan.json"
  python3 scripts/check-plan.py "$root/plan.json"
  python3 scripts/security-scan.py plan
  python3 scripts/security-report.py
  python3 scripts/gate.py plan
  [[ $OPERATION == APPLY ]] || exit 0
  sha256sum -c "$tmp/sum"
  tf apply -input=false -lock-timeout=5m "$tmp/change.tfplan"
  [[ $ROLLOUT != foundation ]] || exit 0
fi
tf output -json > "$tmp/outputs.json"
python3 - "$tmp/outputs.json" <<'PY'
import json, sys
if not json.load(open(sys.argv[1])).get("origins",{}).get("value"):
    raise SystemExit("No regional application deployed")
PY
if [[ $OPERATION != SMOKE_TEST ]]; then
  tf output -json backup_targets > "$tmp/targets.json"
  python3 scripts/reconcile-backup.py "$tmp/targets.json"
fi
[[ $OPERATION != BACKUP_RECONCILE ]] || exit 0
if [[ $OPERATION == APPLY && $ROLLOUT == edge ]]; then
  python3 scripts/lock-origins.py "$tmp/outputs.json"
fi
python3 scripts/smoke-test.py "$tmp/outputs.json"
