# Azure SQL remains available for the original lab. GovPermit uses PostgreSQL.
variable "pg_admin_password" {
  type      = string
  sensitive = true
  ephemeral = true
  default   = ""
}
variable "pg_password_version" {
  type    = number
  default = 1
}
locals {
  permit_regions = var.govpermit == null ? {} : local.workloads
}

resource "azurerm_subnet" "pg" {
  for_each             = local.permit_regions
  name                 = "snet-govpermit-postgres"
  resource_group_name  = data.azurerm_resource_group.regional[each.key].name
  virtual_network_name = module.network[each.key].vnet_name
  address_prefixes     = [each.key == "primary" ? "10.10.40.0/24" : "10.20.40.0/24"]
  delegation {
    name = "postgres"
    service_delegation {
      name    = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_private_dns_zone" "pg" {
  count               = length(local.permit_regions) > 0 ? 1 : 0
  name                = "govpermit.postgres.database.azure.com"
  resource_group_name = data.azurerm_resource_group.global.name
}

resource "azurerm_private_dns_zone_virtual_network_link" "pg" {
  for_each              = local.permit_regions
  name                  = "pg-${each.key}"
  resource_group_name   = data.azurerm_resource_group.global.name
  private_dns_zone_name = azurerm_private_dns_zone.pg[0].name
  virtual_network_id    = module.network[each.key].vnet_id
}

resource "azurerm_postgresql_flexible_server" "writer" {
  count                             = length(local.permit_regions) > 0 ? 1 : 0
  name                              = "gp-${var.unique_suffix}-primary"
  location                          = local.locations.primary
  resource_group_name               = data.azurerm_resource_group.regional["primary"].name
  version                           = "16"
  sku_name                          = "GP_Standard_D2s_v3"
  storage_mb                        = 32768
  backup_retention_days             = 14
  public_network_access_enabled     = false
  delegated_subnet_id               = azurerm_subnet.pg["primary"].id
  private_dns_zone_id               = azurerm_private_dns_zone.pg[0].id
  administrator_login               = "gpoperator"
  administrator_password_wo         = var.pg_admin_password
  administrator_password_wo_version = var.pg_password_version
  tags                              = var.tags
  depends_on                        = [azurerm_private_dns_zone_virtual_network_link.pg]
}

resource "azurerm_postgresql_flexible_server_database" "permits" {
  count     = length(local.permit_regions) > 0 ? 1 : 0
  name      = "govpermit"
  server_id = azurerm_postgresql_flexible_server.writer[0].id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

resource "azurerm_postgresql_flexible_server" "standby" {
  count                         = length(local.permit_regions) == 2 ? 1 : 0
  name                          = "gp-${var.unique_suffix}-standby"
  location                      = lookup(local.locations, "secondary", "centralus")
  resource_group_name           = data.azurerm_resource_group.regional["secondary"].name
  create_mode                   = "Replica"
  source_server_id              = azurerm_postgresql_flexible_server.writer[0].id
  sku_name                      = "GP_Standard_D2s_v3"
  public_network_access_enabled = false
  delegated_subnet_id           = azurerm_subnet.pg["secondary"].id
  private_dns_zone_id           = azurerm_private_dns_zone.pg[0].id
  tags                          = var.tags
  depends_on                    = [azurerm_private_dns_zone_virtual_network_link.pg, azurerm_postgresql_flexible_server_database.permits]
}
output "govpermit_writer" {
  value = try(azurerm_postgresql_flexible_server.writer[0].fqdn, null)
}
output "govpermit_standby" {
  value = try(azurerm_postgresql_flexible_server.standby[0].fqdn, null)
}
