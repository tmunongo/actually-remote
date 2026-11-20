"""Fixed loopback readiness probe; no external URL is accepted."""

import os
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def main():
    host = urlsplit(os.environ.get("BASE_URL", "http://localhost:8000")).netloc
    request = Request("http://127.0.0.1:8000/healthz", headers={"Host": host})
    with urlopen(request, timeout=3) as response:
        if response.status != 200:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
