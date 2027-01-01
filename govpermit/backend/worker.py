"""Durable outbox to SQS and at-least-once processing. No AWS keys in the source."""

import base64
import hashlib
import logging
import os
import time
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from .store import database, managed

log = logging.getLogger("govpermit.worker")


@lru_cache
def service(name):
    return boto3.client(
        name,
        config=Config(
            connect_timeout=4,
            read_timeout=20,
            retries={"total_max_attempts": 3, "mode": "standard"},
        ),
    )


def retrieve(ref):
    response = service("s3").get_object(
        Bucket=os.environ["GOV_BUCKET"], Key=f"cases/{ref}/document"
    )
    return response["Body"].read()


def archive(case):
    raw = case["document"]
    key = f"cases/{case['id']}/document"
    checksum = base64.b64encode(hashlib.sha256(raw).digest()).decode()
    try:
        service("s3").put_object(
            Bucket=os.environ["GOV_BUCKET"],
            Key=key,
            Body=raw,
            IfNoneMatch="*",
            ChecksumSHA256=checksum,
            ServerSideEncryption="aws:kms",
            SSEKMSKeyId=os.environ["GOV_KMS_KEY"],
        )
    except ClientError as e:
        if (
            e.response["ResponseMetadata"]["HTTPStatusCode"] != 412
            or retrieve(case["id"]) != raw
        ):
            raise
    if case["excerpt"]:
        return case["excerpt"]
    response = service("textract").detect_document_text(
        Document={"S3Object": {"Bucket": os.environ["GOV_BUCKET"], "Name": key}}
    )
    text = "\n".join(b["Text"] for b in response["Blocks"] if b["BlockType"] == "LINE")
    return text[:6000] or "No text detected. Check the original document."


def email(recipient):
    service("ses").send_email(
        Source=os.environ["GOV_FROM"],
        Destination={"ToAddresses": [recipient]},
        Message={
            "Subject": {"Data": "GovPermit status update"},
            "Body": {
                "Text": {
                    "Data": "Your application status has changed. Sign in to your resident portal to view the decision."
                }
            },
        },
    )


def dispatch():
    # Mark a short delivery lease in the same transaction as selecting the next job.
    # If the sender crashes, another dispatcher can retry after expiry.
    now = int(time.time())
    with database() as db:
        job = db.execute(
            """UPDATE jobs SET state='queued',available=?
            WHERE id=(SELECT id FROM jobs WHERE state IN ('pending','queued','running') AND available<=?
            ORDER BY available,id LIMIT 1) AND available<=? RETURNING id""",
            (now + 600, now, now),
        ).fetchone()
    if not job:
        return False
    service("sqs").send_message(QueueUrl=os.environ["GOV_QUEUE"], MessageBody=job["id"])
    return True


def process(job_id):
    now = int(time.time())
    with database() as db:
        job = db.execute(
            """UPDATE jobs SET state='running',available=?,attempts=attempts+1
        WHERE id=? AND (state='queued' OR (state='running' AND available<=?))
        RETURNING kind,case_id,attempts""",
            (now + 300, job_id, now),
        ).fetchone()
        if not job:
            return
        case = db.execute(
            """SELECT c.id,c.document,c.excerpt,p.contact FROM cases c JOIN people p ON c.owner=p.email WHERE c.id=?""",
            (job["case_id"],),
        ).fetchone()
    try:
        if job["kind"] == "ingest":
            text = archive(case)
        elif job["kind"] == "email":
            email(case["contact"])
        else:
            raise ValueError("Unknown job type")
        with database() as db:
            if job["kind"] == "ingest":
                db.execute(
                    "UPDATE cases SET document=NULL,excerpt=? WHERE id=?",
                    (text, job["case_id"]),
                )
            db.execute("UPDATE jobs SET state='done' WHERE id=?", (job_id,))
    except Exception:
        attempt = job["attempts"]
        with database() as db:
            db.execute(
                "UPDATE jobs SET state=?,available=? WHERE id=? AND state='running'",
                (
                    "failed" if attempt >= 5 else "pending",
                    now + min(300, 10 * 2**attempt),
                    job_id,
                ),
            )
        if attempt >= 5:
            log.error("job_failed id=%s attempts=%s", job_id, attempt)
        raise


def main():
    if not managed() or not all(
        os.getenv(k) for k in ("GOV_FROM", "GOV_QUEUE", "GOV_KMS_KEY", "GOV_BUCKET")
    ):
        raise RuntimeError("Configure managed worker settings first")
    queue = os.environ["GOV_QUEUE"]
    sqs = service("sqs")
    while True:
        try:
            for _ in range(10):
                if not dispatch():
                    break
            for message in sqs.receive_message(
                QueueUrl=queue,
                WaitTimeSeconds=3,
                VisibilityTimeout=360,
                MaxNumberOfMessages=1,
            ).get("Messages", []):
                process(message["Body"])
                sqs.delete_message(
                    QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"]
                )
        except Exception as exc:
            log.warning("worker_attempt_failed error=%s", type(exc).__name__)
            time.sleep(2)


if __name__ == "__main__":
    main()
