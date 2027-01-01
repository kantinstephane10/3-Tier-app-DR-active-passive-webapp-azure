"""Run after npm run build with unittest discovery."""

import io
import os
import secrets
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from backend.app import REVIEWER, app

HEADERS = {"X-GovPermit": "1", "Origin": "https://testserver"}
CASE = dict(
    title="Front porch",
    category="Building",
    address="218 Willow Lane",
    description="Add a covered porch.",
)
FILE = ("plan.txt", b"Proposed dimensions: 12 ft by 8 ft", "text/plain")


def pdf(pages=1):
    buf = io.BytesIO()
    c = Canvas(buf)
    for _ in range(pages):
        c.drawString(50, 650, "Northbridge permit plan")
        c.showPage()
    c.save()
    return ("plan.pdf", buf.getvalue(), "application/pdf")


class Workflow(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"GOV_MODE": "local", "GOV_DSN": ""}))
        if url := os.getenv("GOV_TEST_DSN"):
            import psycopg
            from psycopg.conninfo import make_conninfo

            schema = "govtest_" + secrets.token_hex(8)
            conn = self.enterContext(psycopg.connect(url, autocommit=True))
            conn.execute("CREATE SCHEMA " + schema)
            self.addCleanup(conn.execute, "DROP SCHEMA " + schema + " CASCADE")
            os.environ["GOV_DSN"] = make_conninfo(
                url, options="-c search_path=" + schema
            )
        self.password = secrets.token_urlsafe(24)
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "GOV_DB": temp + "/test.sqlite",
                    "GOV_LOCAL": "0",
                    "GOV_REVIEWER_PASSWORD": self.password,
                },
            )
        )
        self.client = self.enterContext(
            TestClient(app, base_url="https://testserver", headers=HEADERS)
        )
        self.api = self.client
        self.resident = self.register("first")
        self.assertEqual(self.resident.status_code, 201, self.resident.text)

    def register(self, name):
        return self.api.post(
            "/api/register",
            json={
                "email": name + "@example.org",
                "name": name,
                "password": self.password,
            },
        )

    def submit(self, file=FILE, values=CASE):
        return self.api.post("/api/cases", data=values, files={"document": file})

    def create(self):
        result = self.submit()
        self.assertEqual(result.status_code, 201, result.text)
        return "/api/cases/" + result.json()["id"]

    def login(self, email=REVIEWER):
        r = self.api.post(
            "/api/login", json={"email": email, "password": self.password}
        )
        self.assertEqual(r.status_code, 200, r.text)

    def action(self, case, status, note="Reviewed site plan"):
        return self.api.post(case + "/decision", json={"status": status, "note": note})

    def test_approval_and_pdf(self):
        path = self.create()
        self.assertEqual(self.api.get(path + "/permit").status_code, 409)
        self.login()
        self.assertEqual(self.api.get(path + "/document").content, FILE[1])
        self.assertEqual(self.action(path, "Approved").status_code, 409)
        self.assertEqual(self.action(path, "In review").status_code, 200)
        self.assertEqual(self.action(path, "Approved", " ").status_code, 400)
        self.assertEqual(self.action(path, "Approved").status_code, 200)
        self.assertEqual(self.action(path, "Rejected").status_code, 409)
        self.login("first@example.org")
        case = self.api.get(path).json()
        self.assertEqual(
            [e["status"] for e in case["events"]],
            ["Submitted", "In review", "Approved"],
        )
        self.assertEqual(case["unread"], 1)
        self.api.post(path + "/read?through=999999", json={})
        self.assertEqual(self.api.get(path).json()["unread"], 0)
        page = (
            PdfReader(io.BytesIO(self.api.get(path + "/permit").content))
            .pages[0]
            .extract_text()
        )
        for expected in [case["id"], CASE["title"], "NO LEGAL VALIDITY"]:
            self.assertIn(expected, page)

    def test_rejection(self):
        path = self.create()
        self.login()
        self.action(path, "In review")
        self.assertEqual(
            self.action(path, "Rejected", "Missing details").status_code, 200
        )
        self.login("first@example.org")
        self.assertEqual(
            self.api.get(path).json()["events"][-1]["note"], "Missing details"
        )
        self.assertEqual(self.api.get(path + "/permit").status_code, 409)

    def test_isolation(self):
        path = self.create()
        self.assertEqual(self.action(path, "In review").status_code, 403)
        self.register("second")
        self.assertEqual(self.api.get("/api/dashboard").json()["cases"], [])
        for suffix in ["", "/document", "/permit"]:
            self.assertEqual(self.api.get(path + suffix).status_code, 404)
        self.assertEqual(
            self.api.post(path + "/read?through=999999", json={}).status_code, 404
        )
        self.login()
        self.assertEqual(self.submit().status_code, 403)

    def test_duplicates(self):
        self.create()
        self.assertEqual(self.submit().status_code, 409)
        self.assertEqual(self.register("first").status_code, 409)
        self.assertEqual(len(self.api.get("/api/dashboard").json()["cases"]), 1)

    def test_input_and_role_validation(self):
        self.assertEqual(
            self.submit(values=dict(CASE, category="unrecognized")).status_code, 400
        )
        r = self.api.post(
            "/api/register",
            json=dict(
                name="resident",
                email="other@example.org",
                role="Reviewer",
                password=self.password,
            ),
        )
        self.assertEqual(r.status_code, 422)
        self.assertEqual(
            self.api.post(
                "/api/login", json=dict(email=REVIEWER, password="wrong")
            ).status_code,
            401,
        )

    def test_files(self):
        for file in [
            ("x.pdf", b"junk"),
            ("x.txt", b"\x00"),
            ("x.pdf", b"%PDF-bad"),
            ("x.exe", b"x"),
            pdf(2),
        ]:
            self.assertEqual(self.submit(file).status_code, 400)
        self.assertEqual(
            self.submit(("large.txt", b"0" * (2 * 1024 * 1024 + 1))).status_code, 413
        )
        result = self.submit(pdf())
        self.assertEqual(result.status_code, 201, result.text)
        self.assertIn(
            "Northbridge permit plan",
            self.api.get("/api/cases/" + result.json()["id"]).json()["excerpt"],
        )

    def test_concurrent_decisions(self):
        path = self.create()
        self.login()
        self.action(path, "In review")
        with ThreadPoolExecutor(2) as pool:
            results = list(
                pool.map(
                    lambda s: self.action(path, s).status_code, ["Approved", "Rejected"]
                )
            )
        self.assertEqual(sorted(results), [200, 409])
        self.assertEqual(len(self.api.get(path).json()["events"]), 3)

    def test_session_guards_and_static_assets(self):
        for path in ["/", "/main.js", "/main.css", "/api/health"]:
            self.assertEqual(self.api.get(path).status_code, 200)
        cookie = self.resident.headers["set-cookie"].lower()
        for term in ["httponly", "secure", "samesite=strict"]:
            self.assertIn(term, cookie)
        self.assertEqual(
            self.api.post(
                "/api/logout", headers={"sec-fetch-site": "cross-site"}, json={}
            ).status_code,
            403,
        )
        token = self.api.cookies.get("govsession")
        self.api.post("/api/logout", json={})
        self.api.cookies.set("govsession", token)
        self.assertEqual(self.api.get("/api/dashboard").status_code, 401)
        self.assertEqual(self.api.get("/data/permits.sqlite").status_code, 404)

    def test_filters_and_pages(self):
        for i in range(27):
            response = self.submit(values=dict(CASE, title=f"Porch {i}"))
            self.assertEqual(response.status_code, 201)
        first = self.api.get("/api/dashboard").json()
        self.assertEqual(first["counts"], {"Submitted": 27})
        self.assertEqual(len(first["cases"]), 25)
        page = self.api.get("/api/dashboard?page=2").json()
        self.assertEqual(len(page["cases"]), 2)
        self.assertEqual(self.api.get("/api/dashboard?q=porch%2023").json()["total"], 1)
        self.assertEqual(
            self.api.get("/api/dashboard?status=Rejected").json()["total"], 0
        )
        self.assertEqual(self.api.get("/api/dashboard?page=-1").status_code, 400)

    def test_background_work_and_retry(self):
        from unittest.mock import MagicMock

        from backend import worker
        from backend.store import database

        clients = {k: MagicMock() for k in ["sqs", "s3", "ses", "textract"]}
        clients["textract"].detect_document_text.return_value = {
            "Blocks": [{"BlockType": "LINE", "Text": "Porch plan"}]
        }
        with (
            patch.dict(
                os.environ,
                GOV_BUCKET="training",
                GOV_URL="https://testserver",
                GOV_KMS_KEY="test",
                GOV_QUEUE="test",
                GOV_FROM="test@example.org",
            ),
            patch.object(worker, "service", side_effect=clients.get),
        ):
            with database() as db:
                db.execute("UPDATE people SET contact=email WHERE role='Resident'")
            with patch("backend.app.managed", return_value=True):
                # Only the AWS storage toggle is enabled. Local identities stay isolated.
                with patch("backend.app.federation.portal", return_value="Resident"):
                    with database() as db:
                        db.execute("UPDATE sessions SET portal='Resident'")
                    self.assertEqual(self.submit(pdf(2)).status_code, 400)
                    self.assertEqual(
                        self.submit(("bad.pdf", b"%PDF-broken")).status_code, 400
                    )
                    path = "/api/cases/" + self.submit(pdf()).json()["id"]
                    self.assertTrue(self.api.get(path).json()["processing"])
            job = path.split("/")[-1] + "-file"
            self.assertTrue(worker.dispatch())
            self.assertEqual(
                clients["sqs"].send_message.call_args.kwargs["MessageBody"], job
            )
            clients["s3"].put_object.side_effect = TimeoutError
            with self.assertRaises(TimeoutError):
                worker.process(job)
            with database() as db:
                row = db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
                self.assertEqual(row["state"], "pending")
                db.execute("UPDATE jobs SET available=0")
            clients["s3"].put_object.side_effect = None
            self.assertTrue(worker.dispatch())
            worker.process(job)
            worker.process(job)
            clients["textract"].detect_document_text.assert_called_once()
            self.login()
            with database() as db:
                db.execute(
                    "UPDATE sessions SET portal='Reviewer' WHERE email=?", (REVIEWER,)
                )
            with (
                patch("backend.app.managed", return_value=True),
                patch("backend.app.federation.portal", return_value="Reviewer"),
            ):
                self.assertEqual(self.api.get(path).json()["excerpt"], "Porch plan")
                self.assertEqual(self.action(path, "In review").status_code, 200)
                self.assertEqual(self.action(path, "Approved").status_code, 200)
            self.assertTrue(worker.dispatch())
            notice = path.split("/")[-1] + "-decision"
            worker.process(notice)
            worker.process(notice)
            clients["ses"].send_email.assert_called_once()
            sent = clients["ses"].send_email.call_args.kwargs
            self.assertEqual(sent["Destination"]["ToAddresses"], ["first@example.org"])
            self.assertNotIn("Porch", str(sent))
            self.assertFalse(worker.dispatch())

    def test_federated_sign_in(self):
        import time
        from urllib.parse import parse_qs, urlparse

        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa

        from backend import federation
        from backend.store import database

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        issuer = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_example"
        with (
            patch.dict(
                os.environ,
                GOV_CLIENT="app-id",
                GOV_ISSUER=issuer,
                GOV_URL="https://testserver",
                GOV_LOGIN="https://auth.example.org",
            ),
            patch.object(federation, "managed", return_value=True),
            patch.object(federation, "portal", return_value="Reviewer"),
            patch.object(federation, "keys") as keys,
            patch.object(federation.httpx, "post") as exchange,
        ):
            keys.return_value.get_signing_key_from_jwt.return_value.key = (
                key.public_key()
            )
            start = self.api.get("/api/signin", follow_redirects=False)
            q = parse_qs(urlparse(start.headers["location"]).query)
            self.assertEqual(q["code_challenge_method"], ["S256"])
            nonce = q["nonce"][0]
            claims = {
                "sub": "staff1",
                "email": "staff1@example.org",
                "email_verified": True,
                "aud": "app-id",
                "iat": int(time.time()),
                "exp": int(time.time()) + 1000,
                "iss": issuer,
                "token_use": "id",
                "nonce": nonce,
            }

            def token():
                return jwt.encode(claims, key, algorithm="RS256")

            with self.assertRaises(ValueError):
                federation.validate(token(), nonce)
            claims["cognito:groups"] = ["GovPermitReviewers"]
            with self.assertRaises(ValueError):
                federation.validate(token(), "wrong nonce")
            exchange.return_value.json.return_value = {"id_token": token()}
            url = "/api/callback?code=sample&state=" + q["state"][0]
            self.assertEqual(self.api.get(url, follow_redirects=False).status_code, 303)
            self.assertEqual(self.api.get(url, follow_redirects=False).status_code, 403)
            with database() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT role FROM people WHERE contact=?",
                        ("staff1@example.org",),
                    ).fetchone()["role"],
                    "Reviewer",
                )

    def test_rate_limit_and_session_expiry(self):
        import time

        from backend.store import database

        with database() as db:
            db.execute("UPDATE sessions SET expires=0")
            for _ in range(20):
                db.execute(
                    "INSERT INTO attempts VALUES(?,?)", ("testclient", int(time.time()))
                )
        self.assertEqual(self.api.get("/api/dashboard").status_code, 401)
        self.assertEqual(self.register("newresident").status_code, 429)

    def test_closed_managed_mode(self):
        from backend import federation

        with patch.dict(os.environ, {"GOV_MODE": "managed", "GOV_LOCAL": "1"}):
            with self.assertRaises(RuntimeError):
                federation.config()
        with (
            patch("backend.app.managed", return_value=True),
            patch.dict(os.environ, GOV_URL="https://testserver"),
        ):
            self.assertEqual(self.register("untrusted").status_code, 403)
            self.assertEqual(
                self.api.post(
                    "/api/login", json={"email": REVIEWER, "password": self.password}
                ).status_code,
                403,
            )
            self.assertEqual(
                self.api.post(
                    "/api/logout",
                    json={},
                    headers={"Origin": "https://other.example.org"},
                ).status_code,
                403,
            )

    def test_entra_role_boundary(self):
        import time

        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa

        from backend import federation

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        tenant = "12345678-1234-1234-1234-123456789abc"
        with (
            patch.dict(
                os.environ,
                GOV_MODE="azure",
                GOV_TENANT=tenant,
                GOV_CLIENT=tenant,
                GOV_CLIENT_SECRET=self.password,
                GOV_URL="https://testserver",
            ),
            patch.object(federation, "keys") as keys,
        ):
            federation.config()
            keys.return_value.get_signing_key_from_jwt.return_value.key = (
                key.public_key()
            )
            claims = dict(
                tid=tenant,
                iss=federation.directory() + "/v2.0",
                sub="sample",
                aud=tenant,
                nonce="n",
                exp=int(time.time()) + 600,
                iat=int(time.time()),
            )

            def validate(roles):
                return federation.validate(
                    jwt.encode(dict(claims, roles=roles), key, algorithm="RS256"), "n"
                )

            for role in ("Resident", "Reviewer"):
                self.assertEqual(validate([role])["permit_role"], role)
            for invalid in ([], ["Admin"], ["Resident", "Reviewer"]):
                with self.assertRaises(ValueError):
                    validate(invalid)
            claims["tid"] = "other"
            with self.assertRaises(ValueError):
                validate(["Reviewer"])
