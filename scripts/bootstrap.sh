#!/usr/bin/env bash
# Operator session. The runner cannot grant Azure roles.
set -euo pipefail
umask 077
: "${AZURE_SUBSCRIPTION_ID:?}" "${AZURE_CLIENT_ID:?}" "${STATE_ACCOUNT:?}"
az account set --subscription "$AZURE_SUBSCRIPTION_ID"
export TF_VAR_subscription_id="$AZURE_SUBSCRIPTION_ID"
TF_VAR_service_principal_object_id=$(az ad sp show --id "$AZURE_CLIENT_ID" --query id -o tsv)
export TF_VAR_service_principal_object_id
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
terraform -chdir=bootstrap init -lockfile=readonly -backend-config="storage_account_name=$STATE_ACCOUNT" \
  -backend-config=container_name=bootstrap -backend-config=key=bootstrap.tfstate
terraform -chdir=bootstrap plan -lock-timeout=5m -out="$tmp/plan"
terraform -chdir=bootstrap show -json "$tmp/plan" > "$tmp/plan.json"
python3 scripts/check-plan.py "$tmp/plan.json"
read -rp 'Apply these bootstrap changes? Type BOOTSTRAP to proceed. ' answer
[[ "$answer" == BOOTSTRAP ]] || exit 1
terraform -chdir=bootstrap apply "$tmp/plan"
