"""One bounded renderer for previews, pagination and downloads."""

import base64
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from threading import BoundedSemaphore
from typing import Literal

DocumentKind = Literal["resume", "cover"]
PaperSize = Literal["A4", "Letter"]
SLOTS = BoundedSemaphore(2)
MIN_PAGE_FILL = 0.85


@dataclass(frozen=True)
class RenderedPDF:
    pdf: bytes
    pages: int
    page_fill: tuple[float, ...]


@lru_cache(maxsize=16)
def render_document(
    markdown: str, paper: PaperSize = "A4", kind: DocumentKind = "resume"
) -> RenderedPDF:
    if paper not in {"A4", "Letter"} or kind not in {"resume", "cover"}:
        raise ValueError("Invalid document format")
    if len(markdown) > 100_000:
        raise ValueError("Document exceeds the 100,000 character rendering limit")
    environment = os.environ.copy()
    if sys.platform == "darwin":
        environment.setdefault("DYLD_FALLBACK_LIBRARY_PATH", "/opt/homebrew/lib:/usr/local/lib")
    try:
        with SLOTS:
            result = subprocess.run(
                [sys.executable, "-m", "remotefit.documents.render_worker"],
                input=json.dumps({"markdown": markdown, "paper": paper, "kind": kind}),
                capture_output=True,
                text=True,
                timeout=25,
                check=True,
                env=environment,
            )
        value = json.loads(result.stdout)
        return RenderedPDF(
            base64.b64decode(value["pdf"]), value["pages"], tuple(value["page_fill"])
        )
    except subprocess.SubprocessError, ValueError, KeyError:
        raise ValueError(
            "PDF rendering failed. Check document length and the installed Pango libraries."
        ) from None
