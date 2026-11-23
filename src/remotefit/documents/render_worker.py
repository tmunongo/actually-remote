"""Child process: sanitized content and bundled fonts only, no URL/file fetching."""

import base64
import json
import sys
from html import escape
from pathlib import Path

import markdown
import nh3
from weasyprint import CSS, HTML
from weasyprint.formatting_structure.boxes import LineBox
from weasyprint.text.fonts import FontConfiguration
from weasyprint.urls import URLFetcher, URLFetcherResponse

ASSETS = Path(__file__).parent / "assets"
FONT = Path(__file__).parents[1] / "web/static/fonts/IBMPlexSerif-Regular.woff2"


class AssetFetcher(URLFetcher):
    def fetch(self, url, headers=None):
        if url == "asset:resume-font":
            return URLFetcherResponse(
                url, body=FONT.read_bytes(), headers={"Content-Type": "font/woff2"}
            )
        raise ValueError("Document resource access is disabled")


def safe_html(source: str) -> str:
    return nh3.clean(
        markdown.markdown(source, extensions=["sane_lists"]),
        tags={
            "h1",
            "h2",
            "h3",
            "h4",
            "p",
            "ul",
            "ol",
            "li",
            "strong",
            "em",
            "a",
            "span",
            "br",
            "code",
        },
        attributes={"a": {"href", "title"}},
        url_schemes={"https", "http", "mailto"},
        link_rel="noopener noreferrer",
    )


def page_fill(page) -> float:
    # Keep WeasyPrint's layout internals inside this worker (pinned to major 70).
    box = page._page_box
    bottom = max(
        (
            line.border_box_y() + line.border_height()
            for line in box.descendants()
            if isinstance(line, LineBox)
        ),
        default=box.content_box_y(),
    )
    return max(0.0, min(1.0, (bottom - box.content_box_y()) / box.height))


def main():
    content = json.load(sys.stdin)
    if content["paper"] not in {"A4", "Letter"}:
        raise ValueError("Invalid paper")
    css = ASSETS.joinpath("resume.css").read_text()
    css += """
    @font-face { font-family: Resume; src: url('asset:resume-font'); }
    body { font-family: Resume, serif; }
    @media print { h2, h3 { break-after: avoid; } li { break-inside: avoid; } }
    """
    css += f"@page {{ size: {content['paper']}; }}"
    if content["kind"] == "cover":
        css += "h1 {font-size:18pt;} p {margin-bottom:12pt;} h1 + ul + p {margin-top:18pt;}"
    html = (
        f"<!doctype html><html><head><title>{escape(content['kind'])}</title></head>"
        f"<body><div id='resume'>{safe_html(content['markdown'])}</div></body></html>"
    )
    font_config = FontConfiguration()
    fetcher = AssetFetcher(fail_on_errors=True)
    document = HTML(string=html, url_fetcher=fetcher).render(
        stylesheets=[CSS(string=css, url_fetcher=fetcher, font_config=font_config)],
        font_config=font_config,
    )
    pdf = document.write_pdf()
    assert pdf is not None
    print(
        json.dumps(
            {
                "pages": len(document.pages),
                "page_fill": [page_fill(page) for page in document.pages],
                "pdf": base64.b64encode(pdf).decode(),
            }
        )
    )


if __name__ == "__main__":
    main()
