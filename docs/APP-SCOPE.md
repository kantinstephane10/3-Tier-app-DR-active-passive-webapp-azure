# Application profiles

The Azure release uses the [GovPermit source](../govpermit/) copied from [the original repository](https://github.com/kantinstephane10/govpermit-aws-platform/tree/c8ae0ca519bbb40d249696afa8a95b4954960344) and extended with Entra sign-in, PostgreSQL, VMSS activation and release health. See the [deployment guide](DEPLOYMENT.md).

## Initial demo before release

The supplied nginx/Python demo validates Front Door -> Application Gateway -> web VMSS -> internal Load Balancer -> app VMSS. It intentionally reports database_connected=false: SQL is provisioned separately, but this demo does not run SQL queries. Validate SQL using an Entra administrator from an application VM or a dedicated private management VM, then add your application and managed identity database permissions. The GIF's HA database icons represent Azure-managed replicas, not Terraform-created VMs. NAT is associated with the regional web/app subnets; it does not make a subnet public. Standard NAT here is non-zonal; the image's per-zone NAT positions are logical, not a guarantee of zone-resilient egress. For a production egress design choose a region-supported zone-redundant SKU and validate provider support.
