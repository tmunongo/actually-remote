"""Download licensed, pinned assets; the application makes no runtime CDN requests."""

import base64
import hashlib
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1] / "src/remotefit/web/static"
HTMX_VERSION = "2.0.11"
HTMX_SHA384 = "2OatzQy1H+Zd/IIrjr1TcuDGqLXeHhbooAyJY1KdQMKnr4LZ22k31GBLdYKHmVjg"


def main():
    manifest = []
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        sha = "2e90fe366fdc27c12682db13e5aa20ded3d90908"
        assets = {
            f"vendor/htmx-{HTMX_VERSION}.min.js": f"https://raw.githubusercontent.com/bigskysoftware/htmx/v{HTMX_VERSION}/dist/htmx.min.js",
            "vendor/htmx-LICENSE.txt": f"https://raw.githubusercontent.com/bigskysoftware/htmx/v{HTMX_VERSION}/LICENSE",
            "fonts/LICENSE.txt": f"https://raw.githubusercontent.com/IBM/plex/{sha}/LICENSE.txt",
        }
        for family in ("Sans", "Serif"):
            assets[f"fonts/IBMPlex{family}-Regular.woff2"] = (
                f"https://raw.githubusercontent.com/IBM/plex/{sha}/packages/plex-{family.lower()}"
                f"/fonts/complete/woff2/IBMPlex{family}-Regular.woff2"
            )
        for path, url in assets.items():
            response = client.get(url)
            response.raise_for_status()
            data = response.content
            if (
                path.endswith(".js")
                and base64.b64encode(hashlib.sha384(data).digest()).decode() != HTMX_SHA384
            ):
                raise ValueError("HTMX integrity mismatch")
            target = ROOT / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            manifest.append({"path": path, "url": url, "sha256": hashlib.sha256(data).hexdigest()})
            print(path, len(data))
    (ROOT / "vendor/manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
