"""The only ingestion path from untrusted employer HTML to renderable HTML."""

import html
from urllib.parse import urlsplit

import nh3
from selectolax.lexbor import LexborHTMLParser

TAGS = {
    "h1",
    "h2",
    "h3",
    "h4",
    "p",
    "br",
    "ul",
    "ol",
    "li",
    "strong",
    "b",
    "em",
    "i",
    "a",
    "blockquote",
}


def sanitize(markup: str) -> tuple[str, str]:
    # Greenhouse encodes HTML inside its JSON content string. Decode before
    # sanitizing; never decode after sanitization, which could reactivate markup.
    markup = html.unescape(markup)
    safe = nh3.clean(
        markup,
        tags=TAGS,
        attributes={"a": {"href", "title"}},
        url_schemes={"https", "http", "mailto"},
        link_rel="noopener noreferrer",
        clean_content_tags={"script", "style"},
        set_tag_attribute_values={"a": {"target": "_blank"}},
    )
    parsed = LexborHTMLParser(safe)
    plain = parsed.body.text(separator="\n", strip=True) if parsed.body else ""
    return safe, plain


def public_link(value: str) -> str:
    url = urlsplit(value)
    if url.scheme not in {"https", "http"} or not url.hostname or url.username or url.password:
        raise ValueError("Posting URL must be an HTTP(S) URL without credentials")
    return value
