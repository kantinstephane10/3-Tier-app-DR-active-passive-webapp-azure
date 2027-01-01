variable "app_release" {
  description = "Optional application resources and deployment identity object IDs. Keep values stable after bootstrap."
  type = object({
    suffix    = string
    publisher = string
    primary   = string
    secondary = string
  })
  default = null
  validation {
    condition     = var.app_release == null ? true : can(regex("^[a-z0-9]{5,14}$", var.app_release.suffix))
    error_message = "Use 5 to 14 lowercase letters or digits for suffix."
  }
}

locals {
  app = var.app_release == null ? {} : { govpermit = var.app_release }
}

data "azurerm_client_config" "operator" {}

resource "azurerm_user_assigned_identity" "govpermit" {
  for_each            = local.app
  name                = "govpermit-runtime"
  location            = local.regions.global
  resource_group_name = azurerm_resource_group.workload["global"].name
  tags                = local.tags
}

resource "azurerm_storage_account" "releases" {
  for_each                        = local.app
  name                            = "gprel${each.value.suffix}"
  resource_group_name             = azurerm_resource_group.workload["global"].name
  location                        = local.regions.global
  account_tier                    = "Standard"
  account_replication_type        = "ZRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  blob_properties {
    versioning_enabled = true
    delete_retention_policy { days = 30 }
  }
  tags = local.tags
}

resource "azurerm_storage_container" "releases" {
  for_each              = local.app
  name                  = "releases"
  storage_account_id    = azurerm_storage_account.releases[each.key].id
  container_access_type = "private"
}

resource "azurerm_key_vault" "runtime" {
  for_each                   = local.app
  name                       = "gp-kv-${each.value.suffix}"
  tenant_id                  = data.azurerm_client_config.operator.tenant_id
  location                   = local.regions.global
  resource_group_name        = azurerm_resource_group.workload["global"].name
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  purge_protection_enabled   = true
  soft_delete_retention_days = 30
  tags                       = local.tags
}

resource "azurerm_role_assignment" "runtime_secret" {
  for_each             = local.app
  scope                = azurerm_key_vault.runtime[each.key].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.govpermit[each.key].principal_id
}

resource "azurerm_role_assignment" "runtime_read" {
  for_each             = local.app
  scope                = azurerm_storage_account.releases[each.key].id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = azurerm_user_assigned_identity.govpermit[each.key].principal_id
}

resource "azurerm_role_assignment" "publication" {
  for_each             = var.app_release == null ? toset([]) : toset([var.app_release.publisher, var.app_release.primary, var.app_release.secondary])
  scope                = azurerm_storage_account.releases["govpermit"].id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = each.value
}

resource "azurerm_role_assignment" "promotion" {
  for_each             = var.app_release == null ? {} : { primary = var.app_release.primary, secondary = var.app_release.secondary }
  scope                = azurerm_resource_group.workload[each.key].id
  role_definition_name = "Virtual Machine Contributor"
  principal_id         = each.value
}

output "govpermit_options" {
  value = var.app_release == null ? null : jsonencode({
    govpermit = {
      account     = azurerm_storage_account.releases["govpermit"].name
      vault       = azurerm_key_vault.runtime["govpermit"].name
      identity_id = azurerm_user_assigned_identity.govpermit["govpermit"].id
    }
  })
}
