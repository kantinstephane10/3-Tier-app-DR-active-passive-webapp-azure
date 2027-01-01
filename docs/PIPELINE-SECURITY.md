# Pipeline security

Validation runs without Azure sign-in. Checkout uses full history with persisted credentials disabled. The workflow checks Terraform formatting, both locked roots with backend disabled, shell syntax, Python tests, Gitleaks history and working-tree scans and Trivy configuration scans. The installer verifies SHA-256 digests on the Linux x64 runner.

The rollout reuses validation. Its Azure job uses a GitHub environment and short-lived OIDC tokens. Select required reviewers for azure-lab before enabling deployments. Never grant the CI identity subscription Owner. Protect workflow files and deployment scripts with branch review rules.

The workflow blocks critical findings (including detected secrets and unknown severity), incomplete scans, deletes and replacements. Redacted HTML and JSON reports are retained for seven days. If a credential was exposed, rotate it and remediate the history before retrying. Never paste plan JSON, Terraform state or bearer tokens into issues. Review plan logs for sensitive metadata before allowing public visibility. Use a private repository for real organization deployments.

## Troubleshooting

- Missing settings or confirmation. Compare the environment variable names and case-sensitive confirmation against README.
- Azure login fails. Check the environment subject, tenant, audience and client ID. The client ID differs from the service principal object ID.
- Backend 403. Check workload container permissions, Azure storage firewall and propagation. Operator bootstrap uses a separate container.
- Unexpected resource creations. Stop and confirm the selected subscription, backend keys and migrated resource addresses.
- Apply succeeded but a later step failed. Inspect the current state before retrying. Use BACKUP_RECONCILE or SMOKE_TEST as appropriate. An edge APPLY also reconciles origin guards.
