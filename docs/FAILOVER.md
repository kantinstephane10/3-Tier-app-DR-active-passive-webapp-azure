# Central US recovery from Azure Backup

The [diagram](architecture.gif) depicts the recovery destination. Web and application machines exist there only after restore. Database replication runs continuously. This is an operator-led recovery with downtime. Front Door cannot initiate a restore.

## Before an incident

1. Confirm the primary Recovery Services vault uses GRS and Cross Region Restore. The daily schedule is 23:00 UTC with seven daily points. Reconcile backup after every scale-out. Confirm protection for each Flexible VMSS member individually.
2. After a release passes acceptance, select the protected web and app VMs under Backup items → Azure Virtual Machine and choose Backup Now. Record instance IDs, tier, deployed digest and UTC time. Under Secondary Region confirm usable vaulted points **after** that release for both tiers. A completed local job alone is insufficient. Alert on missing points. Record database replica lag independently.
3. Keep a restricted inventory of Front Door ID, Central US gateway and internal LB address, database endpoints, identity IDs and recovery access. Verify access to independent recovery credentials and runtime secrets during an East US 2 outage. Verify quota and staging storage availability. Do not depend on the primary release account.
4. For an existing warm deployment, stop before applying a plan with removals. Preserve state and recovery points, review retirement of existing secondary VMs and vault separately, and revoke obsolete govpermit-secondary permissions and federation. The deletion gate blocks automatic teardown.

## Declared primary failure only

1. Record incident authorization, start time and acceptable data loss. Suspend Terraform and application releases, isolate primary traffic and fence all primary writers. Keep secondary traffic disabled. Prevent accidental failback when East US 2 returns.
2. Inspect the Central US PostgreSQL replica lag, obtain data-loss approval, promote it and verify a single writable endpoint. GovPermit stores cases and attachments there. Separately fail over the Azure SQL group if the original SQL workload requires it. VM backup does not promote either database.
3. In Azure portal open the primary Recovery Services vault → Backup items → Secondary Region → Azure Virtual Machine. For each selected app VM and then each web VM choose **Restore VM** and a compatible post-release recovery point. Choose **Restore disks** in Central US with a Central US staging account when prompted. Monitor the secondary restore jobs. Stop if no compatible point exists. Never substitute a release pipeline.
4. From each restored specialized OS disk create a private Linux VM in the secondary group. Match OS generation, disk encryption and security type. Reattach restored data disks at original LUNs. Use separate zones where supported and the corresponding app or web subnet. Start with isolated network access, no public IP and no new installation script. Recover two hosts per tier if available. Azure Backup restores individual machines, not VMSS membership or autoscale rules. Track them separately from Terraform.
5. On each restored app host stop the demo, confirm the backed-up /opt/govpermit/current and systemd unit exist, and verify the release digest. Reattach required runtime identity. Securely replace /etc/govpermit.env using the approved runtime configuration and promoted writer DSN, mode 0600, without printing secrets. Restart govpermit.service. Verify /health and /api/health on port 8080 and database reads and writes. Attach app NICs to the secondary internal LB pool **app** and verify healthy probes.
6. On each restored web host change both nginx proxy_pass destinations in /etc/nginx/sites-available/default from the old private IP to the Central US internal LB IP on port 8080. Check the Front Door ID guard, run nginx -t and reload nginx. Validate /health and a request with the expected X-Azure-FDID from inside the network. Add web NICs to the secondary Application Gateway **web** pool. Confirm healthy backends and that requests with a wrong Front Door ID are rejected.
7. After approval, enable the secondary Front Door origin and disable primary, keeping primary fenced. Verify HTTPS, the expected digest, Entra login, submission, reviewer access and attachment retrieval. If validation fails, isolate traffic again. Record elapsed recovery time and observed loss. Protect recovered VMs before sustained use.

## Failback

Keep automation paused. Re-establish replication toward East US 2, validate the rebuilt primary against the recovered release, quiesce writes and reconcile data before switching writers. Validate primary privately, return traffic, disable secondary and monitor. Retire restored machines only under an approved cleanup after verified backups. Review Terraform drift including origin state and database roles before resuming CI/CD.

[Microsoft cross-region restore procedure](https://learn.microsoft.com/azure/backup/backup-azure-arm-restore-vms#cross-region-restore)
