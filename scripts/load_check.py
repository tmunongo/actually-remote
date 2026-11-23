"""50 concurrent local HTTP browsers on an isolated 10k-job catalog; no .env/SMTP."""

import asyncio
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from remotefit.auth.repository import AuthStore
from remotefit.auth.security import COOKIE
from remotefit.settings import Settings
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate
from remotefit.store.models import companies, jobs, metadata, profiles


async def exercise(base, cookies):
    paths = [
        "/?country=ZW&sort=eligibility",
        "/?q=python&country=US&sort=relevance",
        "/?q=python&country=ZW&sort=eligibility&label=confirmed",
    ]
    async with httpx.AsyncClient(
        base_url=base,
        trust_env=False,
        timeout=60,
        limits=httpx.Limits(max_connections=50, max_keepalive_connections=50),
    ) as client:
        for path in paths:
            response = await client.get(path)
            response.raise_for_status()
        durations = []
        statuses = []
        signed = []

        async def request(n):
            headers = {"Cookie": f"{COOKIE}={cookies[n % len(cookies)]}"} if n % 5 == 0 else {}
            start = time.perf_counter()
            response = await client.get(paths[n % 3], headers=headers)
            elapsed = (time.perf_counter() - start) * 1000
            durations.append(elapsed)
            statuses.append(response.status_code)
            if headers:
                signed.append(elapsed)

        for wave in range(3):
            await asyncio.gather(*(request(n) for n in range(wave * 50, (wave + 1) * 50)))
        ordered = sorted(durations)
        return {
            "concurrent_clients": 50,
            "requests": len(durations),
            "signed_in_requests": len(signed),
            "statuses": {str(code): statuses.count(code) for code in set(statuses)},
            "median_ms": round(statistics.median(durations), 2),
            "p95_ms": round(ordered[int(0.95 * (len(ordered) - 1))], 2),
            "max_ms": round(max(durations), 2),
            "signed_in_p95_ms": round(sorted(signed)[int(0.95 * (len(signed) - 1))], 2),
        }


def main():
    Settings.model_config["env_file"] = None
    for field in Settings.model_fields.values():
        if isinstance(field.alias, str):
            os.environ.pop(field.alias, None)
    with tempfile.TemporaryDirectory(prefix="remotefit-p5-load-") as directory:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        os.environ.update(
            DATABASE_URL=f"sqlite:///{directory}/load.db",
            BASE_URL=f"https://localhost:{port}",
            REMOTEFIT_ENV="prod",
            AUTO_INGEST="false",
            SECRET_KEY="synthetic-load-check-secret-with-more-than-32-characters",
            MAILER_BACKEND="smtp",
            SMTP_HOST="smtp.example.invalid",
            MAIL_FROM="signin@example.org",
            CONTACT_EMAIL="contact@example.org",
        )
        migrate()
        engine = build_engine(os.environ["DATABASE_URL"])
        now = datetime.now(UTC).isoformat()
        with engine.begin() as conn:
            conn.execute(
                companies.insert().values(
                    id=1, name="Load fixture", slug="load-fixture", first_seen_at=now
                )
            )
            conn.execute(
                jobs.insert(),
                [
                    dict(
                        id=n,
                        company_id=1,
                        source="lever",
                        external_id=str(n),
                        url="https://example.invalid/job",
                        title=f"Python engineer {n}",
                        description_text="Build reliable software with Python.",
                        workplace_type="remote",
                        content_hash=str(n),
                        first_seen_at=now,
                        last_seen_at=now,
                    )
                    for n in range(1, 10001)
                ],
            )
            conn.execute(
                metadata.tables["job_scope"].insert(),
                [
                    dict(
                        job_id=n,
                        kind="worldwide"
                        if n % 3 == 0
                        else "countries"
                        if n % 3 == 1
                        else "unknown",
                        explicit=int(n % 3 != 2),
                        p_intl=None,
                        hiring_mode="unknown",
                        timezone_approximate=0,
                    )
                    for n in range(1, 10001)
                ],
            )
            conn.execute(
                metadata.tables["job_scope_country"].insert(),
                [dict(job_id=n, country="US") for n in range(1, 10001) if n % 3 == 1],
            )
        cookies = []
        for n in range(10):
            raw, auth = AuthStore(engine).dev_login(f"load-{n}@example.org")
            cookies.append(raw)
            with engine.begin() as conn:
                conn.execute(
                    profiles.update()
                    .where(profiles.c.user_id == auth.user.id)
                    .values(resident_country="ZW", timezone="Africa/Harare")
                )
        engine.dispose()
        # GETs only: the physical loopback transport uses HTTP; production settings
        # and CSP still apply. Cookie headers contain only synthetic session IDs.
        os.environ["BASE_URL"] = f"https://127.0.0.1:{port}"
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "remotefit.web.app:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
            ],
            cwd=directory,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                try:
                    if httpx.get(base + "/healthz", trust_env=False, timeout=1).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Load server did not become ready")
            result = asyncio.run(exercise(base, cookies))
            result.update(
                jobs=10000,
                method=(
                    "One Uvicorn worker, three waves of 50 concurrent real HTTP requests; "
                    "20% signed in; no SMTP/external traffic; excludes HTTPS and reverse proxy."
                ),
                budget_p95_ms=1000,
            )
            Path("docs/load-report.json").write_text(json.dumps(result, indent=2) + "\n")
            print(json.dumps(result, indent=2))
            if result["statuses"] != {"200": 150} or result["p95_ms"] >= 1000:
                raise SystemExit("Concurrent page latency budget exceeded")
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
