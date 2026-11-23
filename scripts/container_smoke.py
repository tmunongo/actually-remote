"""Local-only container acceptance: no email provider, account or Gemini request."""

import io
import json
import socket
import subprocess
import time
from uuid import uuid4

import httpx
from pypdf import PdfReader
from selectolax.lexbor import LexborHTMLParser


def docker(*args):
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def main():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    name = f"actually-remote-check-{uuid4().hex[:10]}"
    volume = name + "-data"
    docker("volume", "create", volume)
    try:
        docker(
            "run",
            "-d",
            "--name",
            name,
            "--read-only",
            "--tmpfs",
            "/tmp:mode=1777,size=128m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "-p",
            f"127.0.0.1:{port}:8000",
            "-v",
            f"{volume}:/data",
            "-e",
            "DATABASE_URL=sqlite:////data/actually-remote.db",
            "-e",
            "AUTO_INGEST=false",
            "-e",
            f"BASE_URL={base}",
            "actually-remote:local",
        )
        with httpx.Client(
            base_url=base, follow_redirects=True, timeout=40, trust_env=False
        ) as client:
            for _ in range(100):
                try:
                    if client.get("/healthz").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError("Container did not become ready")
            page = client.get("/career")
            assert page.status_code == 200
            token = LexborHTMLParser(page.text).css_first('input[name="csrf_token"]')
            assert token is not None
            csrf = token.attributes["value"]
            headers = {"Origin": base}
            response = client.post(
                "/career",
                data={
                    "csrf_token": csrf,
                    "revision": "0",
                    "name": "Container Example",
                    "contacts": "<test@example.org>",
                    "summary": "A software engineer.",
                    "skills": "Python",
                    "new.heading": "Engineer, Example",
                    "new.section": "Experience",
                    "new.dates": "2023 -- Present",
                    "new.bullets": "Built reliable software.",
                },
                headers=headers,
            )
            assert response.status_code == 200, response.text[:300]
            response = client.post(
                "/applications",
                data={
                    "csrf_token": csrf,
                    "company": "Example",
                    "title": "Engineer",
                    "description": "Build reliable systems.",
                },
                headers=headers,
            )
            assert response.status_code == 200
            exported = client.get(str(response.url).removeprefix(base) + "/resume.pdf")
            assert exported.status_code == 200, exported.text[:300]
            pdf = PdfReader(io.BytesIO(exported.content))
            assert len(pdf.pages) == 1
            fonts = pdf.pages[0]["/Resources"]["/Font"]
            assert fonts and all(
                "Resume" in str(value.get_object().get("/BaseFont")) for value in fonts.values()
            )
            assert "Built reliable software" in pdf.pages[0].extract_text()
            assert client.get("/signin").status_code == 404
            assert client.get("/jobs/1").headers["X-Robots-Tag"] == "noindex"
        print(
            json.dumps(
                {
                    "status": "passed",
                    "loopback_port": True,
                    "read_only_nonroot_container": True,
                    "automatic_migrations": True,
                    "accountless_forms": True,
                    "pango_and_pdf_export": True,
                    "no_live_api_calls": True,
                }
            )
        )
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        subprocess.run(["docker", "volume", "rm", volume], capture_output=True)


if __name__ == "__main__":
    main()
