variable "name" {
  type = string
}
variable "resource_group_name" {
  type = string
}
variable "location" {
  type = string
}
variable "tags" {
  type = map(string)
}
variable "network" {
  type = map(string)
}
variable "ssh_public_key" {
  type = string
}
variable "vm_size" {
  type = string
}
variable "instances" {
  type = number
}
variable "database_endpoint" {
  type = string
}

variable "front_door_id" { type = string }

variable "govpermit" {
  description = "Optional shared deployment storage, Key Vault and app VM identity."
  type = object({
    account     = string
    vault       = string
    identity_id = string
  })
  default = null
  validation {
    condition     = var.govpermit == null ? true : (can(regex("^[a-z0-9]{3,24}$", var.govpermit.account)) && can(regex("^[a-zA-Z0-9-]{3,24}$", var.govpermit.vault)))
    error_message = "Invalid storage account or vault."
  }
}

variable "deploy_compute" { type = bool }
