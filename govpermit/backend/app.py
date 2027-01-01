"""GovPermit API and same-origin React portal."""

import hashlib
import hmac
import logging
import os
import re
import secrets
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import federation
from .documents import certificate, extract
from .store import CONFLICT, azure, database, initialize, managed

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 2 * 1024 * 1024
REVIEWER = "reviewer@northbridge.test"
SESSION_SECONDS = 8 * 3600
KINDS = ["Building", "Business", "Environmental", "Transportation", "Professional"]
SUMMARY = """SELECT c.id,c.title,c.category,c.created,c.updated,c.status,c.address,p.name AS applicant,
 EXISTS(SELECT 1 FROM events e WHERE e.case_id=c.id AND e.actor<>c.owner AND e.seen=0) AS unread
 FROM cases c JOIN people p ON c.owner=p.email"""


def now():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()


def derive(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=67108864
    ).hex()


def encode(password):
    salt = secrets.token_hex(16)
    return salt + ":" + derive(password, salt)


@asynccontextmanager
async def lifespan(app):
    if managed():
        federation.config()
        health()
        yield
        return
    initialize()
    with database() as db:
        if not db.execute("SELECT 1 FROM people WHERE role='Reviewer'").fetchone():
            password = os.getenv("GOV_REVIEWER_PASSWORD", "")
            if not 12 <= len(password) <= 128:
                raise RuntimeError(
                    "Set GOV_REVIEWER_PASSWORD to 12–128 characters on first start."
                )
            db.execute(
                "INSERT INTO people(email,name,password,role) VALUES (?,?,?,'Reviewer')",
                (REVIEWER, "Agency reviewer", encode(password)),
            )
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def policy(request: Request, call_next):
    if (
        managed()
        and request.method == "POST"
        and request.headers.get("origin") != os.environ["GOV_URL"]
    ):
        return Response(status_code=403)
    if request.method not in ("GET", "HEAD"):
        if (
            request.headers.get("x-govpermit") != "1"
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return Response(status_code=403)
        length = request.headers.get("content-length", "")
        if not length.isdecimal() or int(length) > LIMIT + 32768:
            return Response(
                '{"detail":"Request exceeds the 2 MB file limit."}',
                413,
                media_type="application/json",
            )
    rid = secrets.token_hex(12)
    start = time.monotonic()
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    if managed():
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    logging.getLogger("uvicorn.error").info(
        "request_id=%s method=%s route=%s status=%s ms=%.1f",
        rid,
        request.method,
        getattr(request.scope.get("route"), "path", "static"),
        response.status_code,
        (time.monotonic() - start) * 1000,
    )
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        }
    )
    return response


def identity(request: Request):
    token = digest(request.cookies.get("govsession", ""))
    with database() as db:
        person = db.execute(
            "SELECT p.email,p.name,p.role FROM people p JOIN sessions s ON s.email=p.email WHERE s.digest=? AND s.expires>? AND s.portal=?",
            (token, int(time.time()), federation.portal()),
        ).fetchone()
    if not person or (
        managed() and not azure() and person["role"] != federation.portal()
    ):
        raise HTTPException(401, "Please sign in again.")
    return dict(person)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=180)
    password: str = Field(min_length=1, max_length=128)


class Registration(Credentials):
    name: str = Field(max_length=60)


def login_session(user, response, lifetime=SESSION_SECONDS):
    token = secrets.token_urlsafe(32)
    stamp = int(time.time())
    with database() as db:
        db.execute("DELETE FROM sessions WHERE expires<=?", (stamp,))
        db.execute(
            "INSERT INTO sessions VALUES(?,?,?,?)",
            (digest(token), user, stamp + lifetime, federation.portal()),
        )
    response.set_cookie(
        "govsession",
        token,
        httponly=True,
        samesite="strict",
        secure=os.getenv("GOV_LOCAL") != "1",
        max_age=lifetime,
    )
    return {"ok": True}


def throttle(request):
    ip = request.client.host if request.client else "unknown"
    stamp = int(time.time())
    with database() as db:
        db.execute("DELETE FROM attempts WHERE stamp<?", (stamp - 60,))
        if (
            db.execute(
                "SELECT count(*) AS total FROM attempts WHERE ip=?", (ip,)
            ).fetchone()["total"]
            >= 20
        ):
            raise HTTPException(429, "Try again in a minute.")
        db.execute("INSERT INTO attempts VALUES(?,?)", (ip, stamp))


@app.post("/api/register", status_code=201)
def register(body: Registration, response: Response, request: Request):
    if managed():
        raise HTTPException(403, "Federated sign-in required.")
    throttle(request)
    email = body.email.strip().lower()
    if (
        len(body.password) < 12
        or len(body.name.strip()) < 2
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
    ):
        raise HTTPException(
            400,
            "Enter a name, an email address and a password of 12 or more characters.",
        )
    try:
        with database() as db:
            db.execute(
                "INSERT INTO people(email,name,password,role) VALUES(?,?,?,'Resident')",
                (email, body.name.strip(), encode(body.password)),
            )
    except CONFLICT:
        raise HTTPException(409, "This address is already registered.")
    return login_session(email, response)


@app.post("/api/login")
def login(body: Credentials, response: Response, request: Request):
    if managed():
        raise HTTPException(403, "Federated sign-in required.")
    throttle(request)
    email = body.email.strip().lower()
    with database() as db:
        person = db.execute(
            "SELECT password FROM people WHERE email=?", (email,)
        ).fetchone()
    salt, expected = person["password"].split(":") if person else ("00" * 16, "")
    if not hmac.compare_digest(derive(body.password, salt), expected):
        raise HTTPException(401, "Incorrect email or password.")
    return login_session(email, response)


@app.get("/api/settings")
def settings():
    return {"managed": managed(), "portal": federation.portal()}


app.get("/api/signin")(federation.begin)


@app.get("/api/callback")
def callback(request: Request, code: str, state: str):
    user, lifetime = federation.callback(request, code, state)
    response = RedirectResponse("/", 303)
    response.delete_cookie("__Host-oidc", secure=True, httponly=True)
    login_session(user, response, lifetime)
    return response


@app.post("/api/logout")
def logout(request: Request, response: Response):
    with database() as db:
        db.execute(
            "DELETE FROM sessions WHERE digest=?",
            (digest(request.cookies.get("govsession", "")),),
        )
    response.delete_cookie("govsession")
    if managed():
        from urllib.parse import urlencode

        if azure():
            return {
                "logout": federation.endpoint("logout")
                + "?"
                + urlencode({"post_logout_redirect_uri": os.environ["GOV_URL"] + "/"})
            }
        return {
            "logout": os.environ["GOV_LOGIN"]
            + "/logout?"
            + urlencode(
                {
                    "client_id": os.environ["GOV_CLIENT"],
                    "logout_uri": os.environ["GOV_URL"] + "/",
                }
            )
        }
    return {"ok": True}


@app.get("/health")
def lb_health():
    health()
    return Response("healthy", media_type="text/plain")


@app.get("/api/health")
def health():
    with database() as db:
        db.execute("SELECT id FROM cases LIMIT 1")
    return {"status": "ok", "release": os.getenv("GOV_RELEASE", "dev")}


@app.get("/api/dashboard")
def dashboard(
    user=Depends(identity),
    page: int = 1,
    q: str = "",
    status: str = "All",
    unread: bool = False,
):
    if page < 1 or page > 1000000 or len(q) > 120 or "\x00" in q:
        raise HTTPException(400, "Invalid search or page.")
    reviewer = user["role"] == "Reviewer"
    base = SUMMARY + ("" if reviewer else " WHERE c.owner=?")
    params = [] if reviewer else [user["email"]]
    clauses = []
    values = params.copy()
    if status != "All":
        clauses.append("status=?")
        values.append(status)
    if unread:
        clauses.append("unread")
    if q:
        clauses.append(
            "lower(title || ' ' || applicant || ' ' || category || ' ' || address || ' ' || id) LIKE ? ESCAPE '!'"
        )
        values.append(
            "%"
            + q.lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")
            + "%"
        )
    sql = (
        " FROM ("
        + base
        + ") AS visible"
        + (" WHERE " + " AND ".join(clauses) if clauses else "")
    )
    with database() as db:
        counts = db.execute(
            "SELECT status, count(*) AS n FROM cases"
            + ("" if reviewer else " WHERE owner=?")
            + " GROUP BY status",
            params,
        ).fetchall()
        total = db.execute("SELECT count(*) AS n" + sql, values).fetchone()["n"]
        notices = (
            0
            if reviewer
            else db.execute(
                "SELECT count(*) AS n FROM ("
                + base
                + ") AS resident_cases WHERE unread",
                params,
            ).fetchone()["n"]
        )
        rows = db.execute(
            "SELECT *" + sql + " ORDER BY created DESC,id DESC LIMIT 25 OFFSET ?",
            [*values, (page - 1) * 25],
        ).fetchall()
    return {
        "user": {"name": user["name"], "role": user["role"]},
        "categories": KINDS,
        "cases": [dict(row) for row in rows],
        "counts": {r["status"]: r["n"] for r in counts},
        "total": total,
        "notices": notices,
    }


def permitted(db, ref, user):
    result = db.execute(
        SUMMARY + " WHERE c.id=? AND (c.owner=? OR ?='Reviewer')",
        (ref, user["email"], user["role"]),
    ).fetchone()
    if not result:
        raise HTTPException(404, "Application not found.")
    return dict(result)


@app.post("/api/cases", status_code=201)
def submit(
    title: str = Form(max_length=80),
    category: str = Form(),
    address: str = Form(max_length=120),
    description: str = Form(max_length=1200),
    document: UploadFile = File(),
    user=Depends(identity),
):
    if user["role"] != "Resident":
        raise HTTPException(403, "Resident access required.")
    fields = [category, title.strip(), address.strip(), description.strip()]
    if category not in KINDS or any(len(x) < 3 or "\0" in x for x in fields):
        raise HTTPException(
            400,
            "Choose a permit category and enter at least three characters in each field.",
        )
    raw = document.file.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise HTTPException(413, "Use a file up to 2 MB.")
    filename = (document.filename or "").replace("\\", "/").split("/")[-1]
    if len(filename) > 120:
        raise HTTPException(400, "Shorten the file name.")
    if not raw or not (
        filename.lower().endswith(".txt")
        or (filename.lower().endswith(".pdf") and raw.startswith(b"%PDF-"))
    ):
        raise HTTPException(400, "Use a PDF or text document.")
    try:
        excerpt = extract(filename, raw, managed_pdf=(managed() and not azure()))
    except (ValueError, subprocess.SubprocessError):
        raise HTTPException(
            400, "Upload a UTF-8 text file or one-page PDF with selectable text."
        )
    fingerprint = hashlib.sha256(("\0".join(fields) + "\0").encode() + raw).hexdigest()
    ref = "GP-" + secrets.token_hex(5).upper()
    stamp = now()
    try:
        with database() as db:
            db.execute(
                "INSERT INTO cases VALUES(?,?,?,?,?,?,'Submitted',?,?,?,?,?,?)",
                (
                    ref,
                    user["email"],
                    *fields,
                    stamp,
                    stamp,
                    filename,
                    excerpt,
                    raw,
                    fingerprint,
                ),
            )
            if managed() and not azure():
                db.execute(
                    "INSERT INTO jobs(id,case_id,kind,state,available) VALUES(?,?,'ingest','pending',0)",
                    (ref + "-file", ref),
                )
            db.execute(
                "INSERT INTO events(case_id,actor,status,note,stamp,seen) VALUES(?,?,'Submitted','Application received.',?,1)",
                (ref, user["email"], stamp),
            )
    except CONFLICT:
        raise HTTPException(409, "This application has already been submitted.")
    return {"id": ref}


@app.get("/api/cases/{ref}")
def details(ref: str, user=Depends(identity)):
    with database() as db:
        result = permitted(db, ref, user)
        result.update(
            dict(
                db.execute(
                    "SELECT filename,description,excerpt,document IS NULL AS archived FROM cases WHERE id=?",
                    (ref,),
                ).fetchone()
            )
        )
        result["events"] = [
            dict(e)
            for e in db.execute(
                "SELECT e.id,e.stamp,e.status,e.note,p.name FROM events e JOIN people p ON p.email=e.actor WHERE case_id=? ORDER BY e.id",
                (ref,),
            )
        ]
        result["failed"] = bool(
            db.execute(
                "SELECT 1 FROM jobs WHERE case_id=? AND kind='ingest' AND state='failed'",
                (ref,),
            ).fetchone()
        )
    result["processing"] = (managed() and not azure()) and not result["archived"]
    return result


@app.post("/api/cases/{ref}/read")
def read(ref: str, through: int, user=Depends(identity)):
    with database() as db:
        permitted(db, ref, user)
        if user["role"] == "Resident":
            db.execute(
                "UPDATE events SET seen=1 WHERE case_id=? AND id<=?", (ref, through)
            )
    return {"ok": True}


class Action(BaseModel):
    status: Literal["In review", "Approved", "Rejected"]
    note: str = Field(default="", max_length=800)


@app.post("/api/cases/{ref}/decision")
def decide(ref: str, action: Action, user=Depends(identity)):
    if user["role"] != "Reviewer":
        raise HTTPException(403, "Reviewer access required.")
    start = action.status == "In review"
    note = action.note.strip()
    if "\x00" in note or (not start and len(note) < 3):
        raise HTTPException(400, "Add a decision note for the applicant.")
    stamp = now()
    with database() as db:
        changed = db.execute(
            "UPDATE cases SET status=?,updated=? WHERE id=? AND status=? AND excerpt IS NOT NULL AND (document IS NULL OR ?=0)",
            (
                action.status,
                stamp,
                ref,
                "Submitted" if start else "In review",
                int(managed() and not azure()),
            ),
        ).rowcount
        if not changed:
            raise HTTPException(
                409, "Status changed or action unavailable. Reopen the application."
            )
        db.execute(
            "INSERT INTO events(case_id,actor,status,note,stamp) VALUES(?,?,?,?,?)",
            (ref, user["email"], action.status, note or "Review started.", stamp),
        )
        if (managed() and not azure()) and not start:
            db.execute(
                "INSERT INTO jobs(id,case_id,kind,state,available) VALUES(?,?,'email','pending',0)",
                (ref + "-decision", ref),
            )
    return {"status": action.status}


@app.get("/api/cases/{ref}/document")
def download(ref: str, user=Depends(identity)):
    with database() as db:
        permitted(db, ref, user)
        row = db.execute(
            "SELECT filename,document FROM cases WHERE id=?", (ref,)
        ).fetchone()
    raw = row["document"]
    if managed() and not azure():
        if raw is not None:
            raise HTTPException(409, "Document processing is pending.")
        from .worker import retrieve

        raw = retrieve(ref)
    return Response(
        raw,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(row["filename"], safe="")
        },
    )


@app.get("/api/cases/{ref}/permit")
def issued(ref: str, user=Depends(identity)):
    with database() as db:
        case = permitted(db, ref, user)
    if case["status"] != "Approved":
        raise HTTPException(409, "The permit has not been approved.")
    return Response(
        certificate(case),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{ref}.pdf"'},
    )


app.mount("/", StaticFiles(directory=ROOT / "dist", html=True), name="portal")
