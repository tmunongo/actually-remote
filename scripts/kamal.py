"""Load operational .env values without shell evaluation, then invoke Kamal.

uv run python scripts/kamal.py config  # Review locally; Kamal may show resolved secrets.
uv run python scripts/kamal.py setup   # Deploy ONLY after the documented launch checks.
"""

import os
import subprocess
import sys

from dotenv import dotenv_values


def main():
    values = {
        key: value
        for key, value in dotenv_values(".env", interpolate=False).items()
        if value is not None
    }
    environment = {**values, **os.environ}
    # No shell expansion, printed environment, credentials in CLI arguments, or
    # automatic setup/deploy. The human supplies an explicit Kamal subcommand.
    if len(sys.argv) < 2:
        raise SystemExit("Supply a Kamal command, such as config or deploy")
    raise SystemExit(subprocess.call(["kamal", *sys.argv[1:]], env=environment))


if __name__ == "__main__":
    main()
