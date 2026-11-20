"""Capture small, unmodified public API samples for adapter tests.

Fixed documented endpoints only. Does not crawl employer HTML.
"""

import json
from pathlib import Path

import httpx

ENDPOINTS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/gitlab/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/spotify?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/linear?includeCompensation=true",
}


def main() -> None:
    target = Path(__file__).resolve().parents[1] / "tests/adapters/fixtures"
    with httpx.Client(
        timeout=30,
        follow_redirects=False,
        headers={
            "User-Agent": "ActuallyRemote/0.1 (+http://localhost:8000/contact; development audit)"
        },
    ) as client:
        for source, endpoint in ENDPOINTS.items():
            response = client.get(endpoint)
            print(source, response.status_code, len(response.content))
            response.raise_for_status()
            data = response.json()
            jobs = data if isinstance(data, list) else data["jobs"]
            print("count", len(jobs), "keys", list(jobs[0]) if jobs else [])
            sample = jobs[:3]
            if isinstance(data, dict):
                data["jobs"] = sample
                if source == "greenhouse":
                    data["meta"]["total"] = len(sample)
            else:
                data = sample
            (target / f"{source}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
            (target / f"{source}.meta.json").write_text(
                json.dumps(
                    {
                        "url": endpoint,
                        "status": response.status_code,
                        "date": response.headers.get("date"),
                        "original_count": len(jobs),
                        "sample_note": (
                            "First three records; Greenhouse total adjusted to sample length."
                        ),
                    },
                    indent=2,
                )
            )


if __name__ == "__main__":
    main()
