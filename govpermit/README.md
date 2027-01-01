# GovPermit

**Azure deployment** · Use the [Azure release guide](../docs/DEPLOYMENT.md). The AWS files retained here are reference material from the original app. The Azure workflows live in the repository root.

A permit application and review portal for the fictional City of Northbridge. Residents submit a project and supporting file. Agency staff review the same record, document a decision, and issue a downloadable training permit.

**React · TypeScript · FastAPI · PostgreSQL · AWS**

![Resident dashboard showing three permit applications](docs/dashboard.png)

[Sign-in screen](docs/login.png) · [Agency review](docs/review.png) · [Mobile dashboard](docs/phone.png) · [Operations and release gates](docs/operations.md)

## Try the complete workflow

Use Linux, Python 3.12, Node.js 22 or 24, and npm. Run the following from the cloned repository in Bash. The password prompt sets the initial local reviewer password. Use a unique value between 12 and 128 characters. Only a salted password hash is saved.

```bash
npm ci
npm run build
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.lock
read -rsp "Initial reviewer password: " GOV_REVIEWER_PASSWORD
echo
export GOV_REVIEWER_PASSWORD
GOV_MODE=local GOV_LOCAL=1 .venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

1. Open [GovPermit](http://127.0.0.1:8000) and choose **Create an account**. Use a fictional resident and a unique password.
2. Choose **New application**, select **Building**, enter a project and address, and upload [project.txt](examples/project.txt). Save the reference number.
3. Open the same address in a separate browser profile. Sign in as `reviewer@northbridge.test` with the password you entered at startup.
4. Open the case, check the extracted text and choose **Start review**. Write a decision note and choose **Approve** or **Reject**.
5. Return to the resident dashboard, select **Refresh**, and open the notification. Approved applications include a PDF marked as a training copy.

Local data persists in `data/permits.sqlite`. Changing the bootstrap password after first use does not rotate it. Use a fresh `GOV_DB` path to start an independent local exercise. Keep the HTTP development server on loopback and use synthetic data only.

## What the app enforces

| Area | Behavior |
| --- | --- |
| Access | Residents can retrieve their own applications and files. Reviewers have a separate queue and cannot submit applications. |
| Workflow | Submitted → In review → Approved or Rejected. A conditional update prevents two reviewers from committing conflicting final decisions. |
| Documents | One single-page PDF or UTF-8 text file up to 2 MiB. Local PDF extraction requires selectable text. The text preview is capped at 6,000 characters. |
| Records | Each transition records the actor, time, status and note. An identical submission from the same resident is rejected. |
| Dashboard | Counts, search, status filters, pagination, unread updates and mobile layouts. |
| Managed profile | Cognito sign-in, PostgreSQL, S3 with KMS, SQS, Textract and SES. A separate worker processes durable jobs. |

![A reviewer examining the uploaded plan before a decision](docs/review.png)

## Run checks

```bash
npm run build
.venv/bin/python -m pip check
.venv/bin/python -m unittest discover -s tests -v
```

The API suite uses isolated SQLite databases by default. To repeat against PostgreSQL, set `GOV_TEST_DSN` to a **disposable test database** with permission to create schemas. Each test creates and drops its own randomly named schema. The suite uses test doubles for AWS calls and verifies a locally signed ID token.

For the Chromium acceptance test, install the test dependency in the same virtual environment.

```bash
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/browser.py
```

Set `GOV_CHROMIUM` to a working Chromium executable if needed. The script starts a temporary server, uses separate browser contexts, restarts the service, verifies downloads and signs out. Set `GOV_SCREENSHOTS` to an existing directory to save screenshots.

## Release scope

This repository contains application code and deployment definitions for a lab. No infrastructure is provisioned by cloning it. The AWS profile needs external identity, networking, storage, monitoring and database configuration. The project has no payment processing, official permit issuance or authorization to handle real citizen records. See the [release checklist](docs/operations.md) before any production decision.
