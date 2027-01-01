"""Bounded PDF text extraction in a separate Linux process, plus sample certificates."""

import io
import subprocess
import sys
import textwrap
from pathlib import Path


def extract(name: str, data: bytes, *, managed_pdf: bool = False) -> str | None:
    if name.lower().endswith(".txt"):
        text = data.decode("utf-8-sig")
        if any(ord(ch) < 32 and ch not in "\n\t\r" for ch in text):
            raise ValueError("Invalid text")
    elif name.lower().endswith(".pdf") and data.startswith(b"%PDF-"):
        # Keep parser failures, CPU and memory spikes out of the web process.
        task = subprocess.run(
            [
                sys.executable,
                "-I",
                str(Path(__file__).resolve()),
                "validate" if managed_pdf else "extract",
            ],
            input=data,
            capture_output=True,
            timeout=7,
            check=True,
        )
        if managed_pdf:
            return None
        text = task.stdout.decode()
    else:
        raise ValueError("Unsupported document")
    text = text.strip()
    if not text:
        raise ValueError("No selectable text")
    return text[:6000]


def certificate(case):
    from reportlab.pdfgen.canvas import Canvas

    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(612, 792))
    c.setTitle("GovPermit | " + case["id"])
    c.setFillColorRGB(0.05, 0.18, 0.26)
    c.rect(0, 630, 612, 162, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(44, 742, "GOVPERMIT    /    CITY OF NORTHBRIDGE")
    c.setFont("Helvetica-Bold", 30)
    c.drawString(44, 676, "Permit approval")
    y = 584
    for label, field in [
        ("Reference", "id"),
        ("Permit category", "category"),
        ("Project", "title"),
        ("Site", "address"),
        ("Applicant", "applicant"),
        ("Decision date (UTC)", "updated"),
    ]:
        c.setFillColorRGB(0.02, 0.42, 0.41)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(44, y, label.upper())
        c.setFont("Helvetica", 14)
        c.setFillColorRGB(0.05, 0.18, 0.26)
        for line in textwrap.wrap(case[field], 42):
            y -= 19
            c.drawString(44, y, line)
        y -= 32
    c.setFont("Helvetica-Bold", 12)
    c.drawString(44, 52, "TRAINING COPY ONLY    /    NO LEGAL VALIDITY")
    c.save()
    return buf.getvalue()


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
    if reader.is_encrypted or len(reader.pages) != 1:
        sys.exit(1)
    if sys.argv[-1] == "validate":
        sys.exit(0)
    sys.stdout.buffer.write(reader.pages[0].extract_text()[:6000].encode())
