import json,sys
plan=json.load(open(sys.argv[1]))
for resource in plan.get("resource_changes", []):
    after = resource["change"].get("after") or {}
    address = resource["address"]
    if resource.get("type") == "azurerm_cdn_frontdoor_origin" and after.get("name") == "secondary" and after.get("enabled") is not False:
        sys.exit("Secondary origin must remain disabled outside manual recovery")
    if resource.get("type") in {"azurerm_orchestrated_virtual_machine_scale_set", "azurerm_linux_virtual_machine", "azurerm_linux_virtual_machine_scale_set", "azurerm_virtual_machine", "azurerm_windows_virtual_machine", "azurerm_windows_virtual_machine_scale_set"}:
        if '["secondary"]' in address or after.get("location", "").lower().replace(" ", "") == "centralus":
            sys.exit("Secondary compute must come from Azure Backup only")
deletes=[r['address'] for r in plan.get('resource_changes',[]) if 'delete' in r['change']['actions']]
if deletes:
    print('Deployment halted: this plan deletes or replaces resources. Review the desired stage and migrations. Addresses:')
    print('\n'.join(deletes))
    sys.exit(1)
print('Plan check passed: no resource deletions or replacements.')
