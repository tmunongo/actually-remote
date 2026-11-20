"""Validate Kamal/Compose with synthetic environment values, never the real .env."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC = {
    "DEPLOY_IMAGE": "example/actually-remote",
    "DEPLOY_HOST": "192.0.2.10",
    "DEPLOY_REGISTRY": "registry.example.invalid",
    "DEPLOY_REGISTRY_USERNAME": "synthetic",
    "PUBLIC_DOMAIN": "jobs.example.org",
    "CONTACT_EMAIL": "contact@example.org",
    "SMTP_HOST": "smtp.example.invalid",
    "SMTP_PORT": "587",
    "SMTP_SECURITY": "starttls",
    "MAIL_FROM": "signin@example.org",
    "TRUSTED_PROXY_IPS": '["172.18.0.2"]',
    "DATA_HOST_PATH": "/srv/actually-remote/data",
    "BACKUP_HOST_PATH": "/srv/actually-remote/backups",
    "KAMAL_REGISTRY_PASSWORD": "synthetic-only",
    "SECRET_KEY": "synthetic-only-long-secret-not-for-live-use",
    "SMTP_USERNAME": "synthetic",
    "SMTP_PASSWORD": "synthetic-only",
    "BACKUP_KEY": "synthetic-only",
}


def main():
    with tempfile.TemporaryDirectory(prefix="remotefit-deploy-config-") as directory:
        root = Path(directory)
        (root / "config").mkdir()
        (root / ".kamal").mkdir()
        shutil.copy(ROOT / "config/deploy.yml", root / "config/deploy.yml")
        shutil.copy(ROOT / ".kamal/secrets.example", root / ".kamal/secrets")
        (root / ".env").write_text("REMOTEFIT_ENV=prod\n")
        shutil.copy(ROOT / "docker-compose.yml", root / "docker-compose.yml")
        environment = {**os.environ, **SYNTHETIC}
        # Kamal config is read-only. Never setup/deploy or contact a registry/SSH host.
        result = subprocess.run(
            ["kamal", "config", "--version", "synthetic-validation"],
            cwd=root,
            env=environment,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise SystemExit("Kamal config failed: " + result.stdout[-1500:] + result.stderr[-200:])
        print("Kamal 2 configuration validated with synthetic secrets")
        result = subprocess.run(
            ["docker", "compose", "config", "--quiet"],
            cwd=root,
            env=environment,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise SystemExit(
                "Compose config failed: " + result.stdout[-1500:] + result.stderr[-200:]
            )
        print("Compose configuration validated with synthetic environment")


if __name__ == "__main__":
    main()
