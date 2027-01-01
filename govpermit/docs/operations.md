# Operations and release gates

## Runtime profiles

Local mode is for a single developer or private test host. Use SQLite or a dedicated development PostgreSQL database via `GOV_DSN`. Keep all local accounts separate from managed identities. Only use `GOV_LOCAL=1` on loopback during HTTP testing. The default session cookie requires HTTPS.

Managed mode uses two web deployments from the same source. Put the resident instance behind the public edge and keep the reviewer instance on the agency network. Give each portal a distinct hostname and Cognito public app client. Run the worker as a separate service. Use the same private PostgreSQL database for both portals and the worker.

| Setting | Where | Value |
| --- | --- | --- |
| GOV_MODE | All | `managed` |
| GOV_DSN | All | PostgreSQL connection string provided by a secret injector |
| GOV_CA | All | Mounted trusted database CA bundle path for full TLS verification |
| GOV_BUCKET, GOV_KMS_KEY | All | Private document bucket and encryption key ARN |
| GOV_QUEUE | All | Standard SQS queue URL |
| AWS_DEFAULT_REGION | All | Region containing the application services |
| GOV_PORTAL | Web | Exactly `Resident` or `Reviewer` |
| GOV_URL | Web | HTTPS origin of this portal without a trailing slash |
| GOV_ISSUER | Web | Cognito user pool issuer URL |
| GOV_LOGIN | Web | HTTPS login domain without a trailing slash |
| GOV_CLIENT | Web | Cognito public client ID for this portal |
| GOV_FROM | Worker | SES sender address approved for the environment |

1. Have the database owner run `python -m backend.store` with the managed database settings to create the initial schema. Keep DDL permissions out of web and worker roles. Plan versioned migrations before changing an existing schema.
2. Enable authorization code flow with PKCE and scopes `openid email profile`. Register each portal's `/api/callback` and its root URL for logout. Configure verified email, staff MFA, enterprise federation and controlled membership in `GovPermitReviewers`. Staff must use the reviewer portal. Remove local password settings.
3. Set up HTTPS, allowlisted origins, private subnets and application security groups. Preserve the browser Origin header. Exclude callback query strings, cookies, credentials and document contents from logs. Disable response caching for authenticated pages. Configure edge request limits, WAF and a request size ceiling aligned with the app.
4. Run the web process as shown in the Dockerfile behind the HTTPS ingress. Point health checks at `/api/health`. The endpoint checks database availability. It does not exercise identity, storage or mail.
5. Run `python -m backend.worker` separately. Give the web role read access to application objects and KMS decryption. Grant the worker scoped S3 read/write, KMS, queue, Textract and SES permissions. Use workload roles and an external secret manager. Keep credentials out of images and Git.

## Processing and recovery

The API stores the initial upload and a pending job in a single database transaction. Encrypt the database, backups and replicas. The worker sends only the job identifier to SQS, conditionally writes the object to S3 and extracts PDF text using Textract. A successful transaction clears the temporary file bytes from the live case row. The API blocks review while processing is incomplete. S3 versioning, malware scanning and retention controls must be configured separately.

Final decisions and email jobs commit together. The notification contains no permit decision. The resident reads the authoritative result after signing in. Repeated messages for completed jobs are ignored. If the process stops after SES accepts an email but before the database records completion, a retry can send a second notice. Reconcile uncertain deliveries before replay.

Monitor worker errors, oldest available job, queue age, failed jobs, database connections, HTTP errors, latency and identity failures. An expired delivery lease permits another attempt. After five handled processing failures the worker marks a job failed. Alert on this state, investigate the external service and verify object checksums or mail delivery before a controlled retry. Configure a queue dead-letter policy for infrastructure failures. Keep a separate immutable audit trail for security events.

## AWS delivery files

The repository includes two packaging paths.

- **EC2 test host.** Connect the GitHub branch to CodePipeline and select CodeBuild with `buildspec.yml`. Its artifact includes the compiled frontend, Python source, pinned wheels and CodeDeploy files. Match Linux architecture and Python 3.12 between builder and host. The host needs systemd, a CodeDeploy agent, curl, Python venv support and a root-only `/etc/govpermit.env` prepared separately. The local test profile needs `GOV_MODE=local` and a generated reviewer password for first startup. The service binds to loopback. Use an authenticated tunnel or an HTTPS proxy with restricted access. Configure automatic rollback on failed health checks. The hooks do not provision networking, secrets or the worker.
- **Containers.** The multistage Dockerfile builds the client and runs API tests before producing a non-root image. Build and scan the image on a trusted runner, push by digest to ECR, then run independent web and worker services. Supply managed configuration at runtime.

## Evidence required before production

| Requirement | Release evidence still needed |
| --- | --- |
| 10,000 concurrent users | Representative workload, latency and error thresholds, connection limits, soak tests and scaling results |
| 99.99% availability | Multi-AZ deployment, synthetic monitoring, failure injection, measured availability over an agreed period |
| 30-minute RTO and 5-minute RPO | Timed regional failover and failback, database and document reconciliation, verified recovery points |
| Seven-year retention | Records-owner approval, enforced lifecycle and legal holds, encrypted backups, successful restore tests |
| Public service security | Independent threat review, dependency and image scanning, MFA evidence, attachment quarantine, immutable audit logs, privacy and accessibility review |
| Functional acceptance | Live federation, AWS permissions, S3, KMS, SQS, Textract and SES tests. Validate permit rules, translations, issuance authority and any required fee processing with the agency. |

The supplied application uses fictional records and clearly marked training PDFs. Do not use it to approve real permits or collect money.
