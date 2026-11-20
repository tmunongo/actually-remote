import json
from pathlib import Path

import pytest
from selectolax.lexbor import LexborHTMLParser

from remotefit.ingest.sanitize import TAGS, public_link, sanitize


@pytest.mark.parametrize("payload", json.loads(Path(__file__).with_name("xss.json").read_text()))
def test_untrusted_markup_cannot_retain_active_content(payload):
    safe, text = sanitize(payload)
    tree = LexborHTMLParser(safe)
    assert tree.root is not None
    for node in tree.root.traverse():
        if node.tag in {"html", "head", "body", "-text"}:
            continue
        assert node.tag in TAGS
        assert not any(a.startswith("on") or a == "style" for a in node.attributes)
        if node.tag == "a":
            assert node.attributes.get("rel") == "noopener noreferrer"
            assert node.attributes.get("target") == "_blank"
            href = node.attributes.get("href") or ""
            assert not href.lower().startswith(("javascript:", "data:", "vbscript:"))
    assert "<script" not in text


def test_encoded_greenhouse_markup_is_decoded_before_cleaning():
    safe, plain = sanitize("&lt;p&gt;Work &amp;amp; life&lt;/p&gt;")
    assert safe == "<p>Work &amp; life</p>"
    assert plain == "Work & life"


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "//evil.test", "https://u:p@example.org", "file:///tmp"]
)
def test_posting_link_schemes(url):
    with pytest.raises(ValueError):
        public_link(url)
