"""Isolated production containers + local HTTPS, synthetic magic link, no SMTP."""

import json
import secrets
import socket
import ssl
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
from selectolax.lexbor import LexborHTMLParser


def docker(*arguments, check=True):
    result = subprocess.run(["docker", *arguments], check=False, capture_output=True, text=True)
    if check and result.returncode:
        raise RuntimeError("Container command failed: " + result.stderr[-2000:])
    return result


def main():
    prefix = "remotefit-p5-" + secrets.token_hex(5)
    names = {key: f"{prefix}-{key}" for key in ("net", "web", "proxy", "data", "certs")}
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"https://localhost:{port}"
    environment = {
        "REMOTEFIT_ENV": "prod",
        "DATABASE_URL": "sqlite:////data/actually-remote.db",
        "BASE_URL": base,
        "SECRET_KEY": secrets.token_hex(32),
        "MAILER_BACKEND": "smtp",
        "SMTP_HOST": "smtp.example.invalid",
        "MAIL_FROM": "signin@example.org",
        "CONTACT_EMAIL": "contact@example.org",
    }
    flags = [value for key, item in environment.items() for value in ("--env", f"{key}={item}")]
    try:
        docker("network", "create", names["net"])
        with tempfile.TemporaryDirectory(prefix="remotefit-p5-tls-") as directory:
            root = Path(directory)
            caddy = root / "Caddyfile"
            caddy.write_text(
                "{\n log {\n output discard\n }\n}\n"
                "https://localhost {\n tls internal\n reverse_proxy web:8000\n}\n"
            )
            docker(
                "run",
                "--detach",
                "--name",
                names["web"],
                "--network",
                names["net"],
                "--network-alias",
                "web",
                "--volume",
                f"{names['data']}:/data",
                "--read-only",
                "--tmpfs",
                "/tmp:mode=1777,size=64m",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges:true",
                *flags,
                "actually-remote:p5",
            )
            docker(
                "create",
                "--name",
                names["proxy"],
                "--network",
                names["net"],
                "--publish",
                f"127.0.0.1:{port}:443",
                "--volume",
                f"{names['certs']}:/data",
                "--log-driver",
                "none",
                "caddy:2.11.9",
            )
            docker("cp", str(caddy), f"{names['proxy']}:/etc/caddy/Caddyfile")
            docker("start", names["proxy"])
            certificate = root / "root.crt"
            for _ in range(150):
                copied = docker(
                    "cp",
                    f"{names['proxy']}:/data/caddy/pki/authorities/local/root.crt",
                    str(certificate),
                    check=False,
                )
                if copied.returncode == 0:
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("Local TLS root certificate did not become ready")
            context = ssl.create_default_context(cafile=str(certificate))
            with httpx.Client(
                base_url=base, verify=context, trust_env=False, timeout=10, follow_redirects=False
            ) as client:
                for _ in range(100):
                    try:
                        if client.get("/healthz").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("Production web container did not become ready")
                # Issue only a synthetic local token. No SMTP call or real account.
                seed = """from remotefit.settings import Settings
from remotefit.store.database import build_engine
from remotefit.store.models import companies, jobs
from remotefit.auth.repository import AuthStore
from remotefit.services.assessment import reassess

engine = build_engine(Settings().database_url)
with engine.begin() as conn:
    conn.execute(
        companies.insert().values(
            id=1, name="Container fixture", slug="container", first_seen_at="now"
        )
    )
    conn.execute(
        jobs.insert().values(
            id=1,
            company_id=1,
            source="lever",
            external_id="container:1",
            url="https://example.invalid/job",
            title="Container engineer",
            location_raw="Worldwide",
            description_text="Work from anywhere in the world",
            workplace_type="remote",
            content_hash="one",
            first_seen_at="now",
            last_seen_at="now",
        )
    )
reassess(engine)
AuthStore(engine).create_admin("container-test@example.org")
print(AuthStore(engine).issue("container-test@example.org"))
engine.dispose()
"""
                token = docker("exec", names["web"], "python", "-c", seed).stdout.strip()
                assert len(token) == 43
                job = client.get("/jobs/1")
                assert job.status_code == 200 and job.headers["x-robots-tag"] == "index, follow"
                page = client.get("/signin/confirm", params={"token": token})
                csrf = LexborHTMLParser(page.text).css_first('input[name="csrf_token"]')
                assert csrf is not None
                signed = client.post(
                    "/signin/confirm",
                    data={"token": token, "csrf_token": csrf.attributes["value"]},
                    headers={"Origin": base},
                )
                assert signed.status_code == 303
                cookie = signed.headers["set-cookie"]
                assert (
                    "Secure" in cookie
                    and "HttpOnly" in cookie
                    and "SameSite=lax" in cookie
                    and "__Host-remotefit=" in cookie
                )
                profile = client.get("/profile")
                assert profile.status_code == 200
                csrf = LexborHTMLParser(profile.text).css_first('input[name="csrf_token"]')
                assert csrf is not None
                headers = {"Origin": base, "X-CSRF-Token": csrf.attributes["value"]}
                assert client.get("/admin/health").status_code == 200
                assert client.get("/jobs/1").headers["x-robots-tag"] == "noindex"
                assert (
                    client.post(
                        "/admin/suppress",
                        data={
                            "subject": "job",
                            "subject_id": "1",
                            "reason": "Synthetic takedown drill",
                        },
                        headers=headers,
                    ).status_code
                    == 303
                )
                assert client.get("/jobs/1").status_code == 404
                for path in ("/privacy", "/terms", "/contact", "/estimates", "/static/css/app.css"):
                    response = client.get(path)
                    assert response.status_code == 200
                    assert "'unsafe-inline'" not in response.headers["content-security-policy"]
                assert client.get("/profile/export").status_code == 200
                logs = docker("logs", names["web"]).stdout + docker("logs", names["web"]).stderr
                assert token not in logs and "container-test@example.org" not in logs
                assert "smtp.example.invalid" not in logs
                proxy = json.loads(docker("inspect", names["proxy"]).stdout)[0]
                assert proxy["HostConfig"]["LogConfig"]["Type"] == "none"
                info = json.loads(docker("inspect", names["web"]).stdout)[0]
                assert info["Config"]["User"] == "10001:10001"
                assert info["HostConfig"]["ReadonlyRootfs"]
                assert (
                    docker("exec", names["web"], "python", "-m", "remotefit.ops.probe").returncode
                    == 0
                )
                report = {
                    "status": "passed",
                    "python": "3.15.2",
                    "architecture": docker(
                        "exec",
                        names["web"],
                        "python",
                        "-c",
                        "import platform; print(platform.machine())",
                    ).stdout.strip(),
                    "non_root": True,
                    "read_only_image": True,
                    "local_https": True,
                    "production_startup_and_migration": True,
                    "magic_link_post_and_secure_cookie": True,
                    "admin_and_takedown": True,
                    "public_and_personal_indexing": True,
                    "policy_pages_csp_and_assets": True,
                    "authenticated_export": True,
                    "token_email_log_privacy": True,
                    "proxy_logs_disabled": True,
                    "method": (
                        "Ephemeral containers, isolated network/volumes, internal local CA, "
                        "synthetic account only. No real .env, SMTP, public DNS or live deployment."
                    ),
                }
                Path("docs/container-report.json").write_text(json.dumps(report, indent=2) + "\n")
                print(json.dumps(report, indent=2))
    finally:
        for key in ("proxy", "web"):
            docker("rm", "--force", names[key], check=False)
        docker("network", "rm", names["net"], check=False)
        for key in ("data", "certs"):
            docker("volume", "rm", names[key], check=False)


if __name__ == "__main__":
    main()
