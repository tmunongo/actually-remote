import asyncio
import gzip

import httpcore
import httpx
import pytest

from remotefit.netsafe.fetch import PinnedTransport, UnsafeURL, public_ip, safe_fetch, validate_url
from remotefit.services.importing import recognize


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.100.100.200",
        "168.63.129.16",
        "224.0.0.1",
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "ff02::1",
        "::ffff:127.0.0.1",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
    ],
)
def test_private_special_metadata_and_transition_ips(address):
    assert not public_ip(address)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://user:pass@example.org",
        "http://example.org:22",
        "https://example.org/#fragment",
        "https://example.org/\\localhost",
        "http://127.0.0.1\n",
    ],
)
def test_unsafe_url_syntax(url):
    with pytest.raises(UnsafeURL):
        validate_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://linkedin.com/jobs/1",
        "https://indeed.com/viewjob/1",
        "https://jobs.lever.co.evil.example/company/1",
        "https://jobs.lever.co@127.0.0.1/company/1",
        "https://jobs.lever.co/company/%2Fetc%2Fpasswd",
        "http://localhost/company/1",
    ],
)
def test_import_host_and_path_allowlist(url):
    with pytest.raises(ValueError):
        recognize(url)


def test_ats_recognition():
    assert recognize("https://job-boards.greenhouse.io/acme/jobs/123") == (
        "greenhouse",
        "acme",
        "123",
    )
    assert recognize("https://jobs.lever.co/acme/abc-123") == ("lever", "acme", "abc-123")
    assert recognize("https://jobs.ashbyhq.com/acme") == ("ashby", "acme", None)


def fetch_response(response, **options):
    async def resolver(host, port):
        return ("93.184.216.34",)

    return asyncio.run(
        safe_fetch(
            "https://public.example/data",
            user_agent="Test/1",
            resolver=resolver,
            transport_factory=lambda *_: httpx.MockTransport(lambda _: response),
            **options,
        )
    )


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>"),
        httpx.Response(
            200,
            headers={"content-type": "application/json", "content-length": "9999"},
            content=b"{}",
        ),
        httpx.Response(
            200,
            headers={"content-type": "application/json", "content-encoding": "gzip"},
            content=gzip.compress(b"{}"),
        ),
        httpx.Response(200, headers={"content-type": "application/json"}, content=b"123456789"),
    ],
)
def test_type_encoding_length_and_stream_size_are_bounded(response):
    with pytest.raises((UnsafeURL, httpx.DecodingError)):
        fetch_response(response, max_bytes=5)


def test_safe_json_and_redirect_validation():
    result = fetch_response(
        httpx.Response(200, headers={"content-type": "application/json"}, content=b"{}")
    )
    assert result.body == b"{}"
    calls = []

    async def resolver(host, port):
        calls.append(host)
        return ("127.0.0.1",) if host == "internal.example" else ("93.184.216.34",)

    transport = httpx.MockTransport(
        lambda _: httpx.Response(302, headers={"location": "https://internal.example/metadata"})
    )
    with pytest.raises(UnsafeURL):
        asyncio.run(
            safe_fetch(
                "https://public.example",
                user_agent="Test",
                resolver=resolver,
                transport_factory=lambda *_: transport,
            )
        )
    assert calls == ["public.example", "internal.example"]
    with pytest.raises(UnsafeURL):
        fetch_response(httpx.Response(302, headers={"location": "/loop"}), max_redirects=1)


def test_total_timeout_includes_dns():
    async def resolver(*_):
        await asyncio.sleep(10)

    with pytest.raises(TimeoutError):
        asyncio.run(
            safe_fetch("https://public.example", user_agent="Test", resolver=resolver, timeout=0.01)
        )


def test_mixed_public_private_dns_answers_are_rejected_before_transport():
    async def resolver(*_):
        return ("93.184.216.34", "127.0.0.1")

    def transport(*_):
        pytest.fail("No connection may be attempted")

    with pytest.raises(UnsafeURL):
        asyncio.run(
            safe_fetch(
                "https://public.example",
                user_agent="Test",
                resolver=resolver,
                transport_factory=transport,
            )
        )


class ScriptedStream(httpcore.AsyncNetworkStream):
    def __init__(self):
        self.sni = None
        self.writes = []
        self.responses = [
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
            b"Content-Length: 2\r\nConnection: close\r\n\r\n{}",
            b"",
        ]

    async def read(self, max_bytes, timeout=None):
        return self.responses.pop(0)

    async def write(self, buffer, timeout=None):
        self.writes.append(buffer)

    async def aclose(self):
        pass

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        self.sni = server_hostname
        return self

    def get_extra_info(self, info):
        return None


class RecordingBackend(httpcore.AsyncNetworkBackend):
    def __init__(self):
        self.connections = []
        self.stream = ScriptedStream()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        self.connections.append((host, port))
        return self.stream


def test_dns_rebinding_cannot_change_connection_ip_and_tls_keeps_original_name():
    backend = RecordingBackend()
    resolutions = []

    async def resolver(host, port):
        resolutions.append(host)
        return ("93.184.216.34",) if len(resolutions) == 1 else ("127.0.0.1",)

    result = asyncio.run(
        safe_fetch(
            "https://public.example/job",
            user_agent="Test",
            resolver=resolver,
            transport_factory=lambda host, addresses: PinnedTransport(
                host, addresses, backend=backend
            ),
        )
    )
    assert result.body == b"{}"
    assert resolutions == ["public.example"]
    assert backend.connections == [("93.184.216.34", 443)]
    assert backend.stream.sni == "public.example"
    assert b"Host: public.example" in b"".join(backend.stream.writes)


def test_apply_url_and_greenhouse_query_identify_the_specific_job():
    assert recognize("https://jobs.lever.co/acme/abc-123/apply") == ("lever", "acme", "abc-123")
    assert recognize("https://jobs.ashbyhq.com/acme/abc-123/application") == (
        "ashby",
        "acme",
        "abc-123",
    )
    assert recognize("https://boards.greenhouse.io/acme?gh_jid=123") == (
        "greenhouse",
        "acme",
        "123",
    )


def test_https_redirect_cannot_downgrade_transport():
    with pytest.raises(UnsafeURL, match="downgrade"):
        fetch_response(httpx.Response(302, headers={"location": "http://public.example/data"}))
