#!/usr/bin/env bash
# Run once as an Azure operator in Bash, outside GitHub Actions.
set -euo pipefail
: "${AZURE_SUBSCRIPTION_ID:?}" "${AZURE_CLIENT_ID:?}" "${STATE_ACCOUNT:?}"
[[ $STATE_ACCOUNT =~ ^[a-z0-9]{3,24}$ ]]
group=rg-azure-dr-tfstate
az account set --subscription "$AZURE_SUBSCRIPTION_ID"
principal=$(az ad sp show --id "$AZURE_CLIENT_ID" --query id -o tsv)
operator=$(az ad signed-in-user show --query id -o tsv)
az group create -n "$group" -l eastus2 -o none
if ! az storage account show -g "$group" -n "$STATE_ACCOUNT" -o none 2>/dev/null; then
  az storage account create -g "$group" -n "$STATE_ACCOUNT" -l eastus2 --sku Standard_LRS --kind StorageV2 \
    --https-only true --min-tls-version TLS1_2 --allow-blob-public-access false --allow-shared-key-access false -o none
fi
account=$(az storage account show -g "$group" -n "$STATE_ACCOUNT" --query id -o tsv)
az storage account blob-service-properties update --account-name "$STATE_ACCOUNT" -g "$group" \
  --enable-versioning true --enable-delete-retention true --delete-retention-days 30 \
  --enable-container-delete-retention true --container-delete-retention-days 30 -o none
grant() {
  local scope=$1 id=$2 kind=$3 role='Storage Blob Data Contributor'
  if [[ $(az role assignment list --scope "$scope" --query "[?principalId=='$id' && roleDefinitionName=='$role'] | length(@)" -o tsv) == 0 ]]; then
    az role assignment create --role "$role" --scope "$scope" --assignee-object-id "$id" --assignee-principal-type "$kind" -o none
  fi
}
grant "$account" "$operator" User
for container in tfstate bootstrap; do
  az storage container-rm create --storage-account "$STATE_ACCOUNT" --resource-group "$group" --name "$container" -o none
done
grant "$account/blobServices/default/containers/tfstate" "$principal" ServicePrincipal
echo "Use service_principal_object_id=$principal for bootstrap. Allow time for role propagation."
