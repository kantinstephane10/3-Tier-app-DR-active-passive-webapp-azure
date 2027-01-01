# Application profiles

The Azure release uses the [GovPermit source](../govpermit/) copied from [the original repository](https://github.com/kantinstephane10/govpermit-aws-platform/tree/c8ae0ca519bbb40d249696afa8a95b4954960344) and extended with Entra sign-in, PostgreSQL, VMSS activation and release health. See the [deployment guide](DEPLOYMENT.md).

## Initial demo before release

The supplied nginx/Python demo validates Front Door -> Application Gateway -> web VMSS -> internal Load Balancer -> app VMSS. The demo reports database_connected=false. Test the actual database with GovPermit /api/health after release. Standard NAT here is non-zonal; the image's per-zone NAT positions are logical, not a guarantee of zone-resilient egress. For a production egress design choose a region-supported zone-redundant SKU and validate provider support.
