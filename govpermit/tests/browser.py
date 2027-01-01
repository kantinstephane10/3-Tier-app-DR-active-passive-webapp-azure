"""Browser acceptance check using a disposable database and two isolated cookies."""

import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

root = Path(__file__).resolve().parents[1]
pw = secrets.token_urlsafe(24)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
base = f"http://127.0.0.1:{port}"


def run_server(tmp):
    server = subprocess.Popen(
        [
            os.getenv("GOV_PYTHON", ".venv/bin/python"),
            "-m",
            "uvicorn",
            "backend.app:app",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env={
            **os.environ,
            "GOV_MODE": "local",
            "GOV_DSN": "",
            "GOV_LOCAL": "1",
            "GOV_REVIEWER_PASSWORD": pw,
            "GOV_DB": tmp + "/browser.sqlite",
        },
        cwd=root,
    )
    for _ in range(100):
        try:
            with urlopen(base + "/api/health", timeout=2) as res:
                if res.status == 200:
                    return server
        except OSError:
            time.sleep(0.1)
    server.terminate()
    raise RuntimeError("Server did not start")


def snap(page, name):
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    if path := os.getenv("GOV_SCREENSHOTS"):
        page.screenshot(path=f"{path}/{name}.png", full_page=True)


def click(page, text):
    page.get_by_role("button", name=text, exact=True).click()


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    server = run_server(tmp)
    try:
        b = p.chromium.launch(
            executable_path=os.getenv("GOV_CHROMIUM") or shutil.which("chromium")
        )
        resident = b.new_page(viewport={"width": 1300, "height": 850})
        staff = b.new_page(viewport={"width": 1300, "height": 850})
        errors = []
        for page in [resident, staff]:
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.set_default_timeout(20000)
            page.goto(base)
            expect(page.get_by_text("Welcome back")).to_be_visible()
        snap(resident, "login")
        click(resident, "Create an account")
        resident.get_by_label("Full name").fill("Michael Rivera")
        resident.get_by_label("Email address").fill("michael@example.org")
        resident.get_by_label("Password").fill(pw)
        click(resident, "Create account")
        for i, title in enumerate(
            ["Covered front porch", "Neighborhood bookstore", "Tree replacement"]
        ):
            click(resident, "New application")
            resident.locator("select").select_option(index=i + 1)
            resident.get_by_label("Project name").fill(title)
            resident.get_by_label("Site address").fill("218 Willow Lane")
            resident.get_by_label("Project description").fill(
                "Review attached project plan."
            )
            resident.locator("input[type=file]").set_input_files(
                root / "examples/project.txt"
            )
            submit = resident.locator("form button[type=submit]")
            expect(submit).to_have_text("Submit application", timeout=15000)
            submit.click()
            click(resident, "Back to applications")
        staff.get_by_label("Email address").fill("reviewer@northbridge.test")
        staff.get_by_label("Password").fill(pw)
        click(staff, "Sign in")
        staff.get_by_text("Covered front porch").click()
        expect(staff.locator("pre")).to_contain_text("Michael Rivera")
        with staff.expect_download() as dl:
            staff.get_by_text("project.txt").click()
        assert (
            dl.value.path().read_bytes() == (root / "examples/project.txt").read_bytes()
        )
        click(staff, "Start review")
        staff.get_by_label("Decision note").fill(
            "The site plan meets the permit criteria."
        )
        snap(staff, "review")
        click(staff, "Approve")
        expect(staff.get_by_text("Download permit PDF")).to_be_visible()
        click(staff, "Back to queue")
        staff.get_by_text("Neighborhood bookstore").click()
        click(staff, "Start review")
        expect(staff.get_by_label("Decision note")).to_be_visible()
        server.terminate()
        server.wait(timeout=10)
        server = run_server(tmp)
        resident.reload()
        expect(resident.locator(".row")).to_have_count(3)
        snap(resident, "dashboard")
        resident.set_viewport_size({"width": 390, "height": 844})
        snap(resident, "phone")
        click(resident, "Unread updates")
        expect(resident.locator(".row")).to_have_count(2)
        resident.get_by_text("Covered front porch").click()
        expect(
            resident.get_by_text("The site plan meets the permit criteria.")
        ).to_be_visible()
        snap(resident, "mobile-case")
        with resident.expect_download() as pdf:
            resident.get_by_text("Download permit PDF").click()
        assert pdf.value.path().read_bytes().startswith(b"%PDF-")
        click(resident, "Sign out")
        expect(resident.get_by_text("Welcome back")).to_be_visible()
        assert not errors, errors
        b.close()
        print(
            "PASS: registration, uploads, review, restart, unread filter, mobile views, downloads and logout"
        )
    finally:
        server.terminate()
        server.wait(timeout=10)
