"""Bounded, DNS-pinned requests with original Host/TLS SNI and per-hop validation."""

import asyncio
import ipaddress
import socket
import ssl
from collections.abc import AsyncIterable, Callable
from dataclasses import dataclass
from typing import cast
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx


class UnsafeURL(ValueError):
    pass


@dataclass(frozen=True)
class Fetched:
    url: str
    body: bytes
    content_type: str


def validate_url(value: str, allowed_hosts: frozenset[str] | None = None) -> tuple[str, int]:
    try:
        url = urlsplit(value)
        host = (url.hostname or "").encode("idna").decode("ascii").lower()
        port = url.port or (443 if url.scheme == "https" else 80)
        if (
            url.scheme not in {"http", "https"}
            or not host
            or url.username is not None
            or url.password is not None
            or port not in {80, 443}
            or url.fragment
            or "\\" in value
            or any(ord(c) < 33 for c in value)
        ):
            raise UnsafeURL("Use a public HTTP(S) URL without credentials or a fragment")
        if allowed_hosts is not None and host not in allowed_hosts:
            raise UnsafeURL("Host is not an approved ATS endpoint")
        return host, port
    except ValueError, UnicodeError:
        raise UnsafeURL("Invalid or unapproved URL") from None


def public_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
        if isinstance(ip, ipaddress.IPv6Address):
            # Block mapped IPv4, NAT64, 6to4 and Teredo transition addresses.
            if (
                ip.ipv4_mapped
                or ip.sixtofour
                or ip.teredo
                or ip in ipaddress.ip_network("64:ff9b::/96")
                or ip in ipaddress.ip_network("64:ff9b:1::/48")
            ):
                return False
        return (
            ip.is_global and not ip.is_multicast and not ip.is_reserved and value != "168.63.129.16"
        )
    except ValueError:
        return False


async def resolve_public(host: str, port: int) -> tuple[str, ...]:
    values = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = tuple(dict.fromkeys(str(row[4][0]) for row in values))
    if not addresses or not all(public_ip(value) for value in addresses):
        raise UnsafeURL("Destination does not resolve exclusively to public addresses")
    return addresses


class PinnedBackend(httpcore.AsyncNetworkBackend):
    def __init__(self, host: str, addresses: tuple[str, ...], backend=None):
        self.host, self.addresses = host, addresses
        self.backend: httpcore.AsyncNetworkBackend = backend or cast(
            httpcore.AsyncNetworkBackend, httpcore.AnyIOBackend()
        )

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if host != self.host:
            raise UnsafeURL("Connection host differs from validated host")
        # The connection receives an IP literal. DNS is never resolved a second
        # time for the original hostname, including when DNS changes mid-request.
        return await self.backend.connect_tcp(
            self.addresses[0],
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise UnsafeURL("Unix sockets are forbidden")

    async def sleep(self, seconds):
        await asyncio.sleep(seconds)


class CoreStream(httpx.AsyncByteStream):
    def __init__(self, response: httpcore.Response):
        self.response = response
        assert isinstance(response.stream, AsyncIterable)
        self.stream = response.stream

    async def __aiter__(self):
        async for chunk in self.stream:
            yield chunk

    async def aclose(self):
        await self.response.aclose()


class PinnedTransport(httpx.AsyncBaseTransport):
    def __init__(self, host: str, addresses: tuple[str, ...], backend=None):
        self.pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl.create_default_context(),
            network_backend=PinnedBackend(host, addresses, backend),
            max_connections=2,
            max_keepalive_connections=0,
            retries=0,
        )

    async def handle_async_request(self, request):
        response = await self.pool.handle_async_request(
            httpcore.Request(
                method=request.method,
                url=httpcore.URL(
                    scheme=request.url.raw_scheme,
                    host=request.url.raw_host,
                    port=request.url.port,
                    target=request.url.raw_path,
                ),
                headers=request.headers.raw,
                content=request.stream,
                extensions=request.extensions,
            )
        )
        return httpx.Response(
            response.status,
            headers=response.headers,
            stream=CoreStream(response),
            extensions=response.extensions,
        )

    async def aclose(self):
        await self.pool.aclose()


# Limits span redirect hops and callers inside this process. The ingest scheduler
# has its own <=2-host guard for fixed endpoints. MVP web imports are serialized
# separately and never fetch arbitrary HTML (so no robots fetch is needed here).
_locks: dict[tuple[asyncio.AbstractEventLoop, str], asyncio.Semaphore] = {}


async def safe_fetch(
    url: str,
    *,
    user_agent: str,
    allowed_hosts: frozenset[str] | None = None,
    content_types: frozenset[str] = frozenset({"application/json"}),
    max_bytes: int = 33554432,
    max_redirects: int = 3,
    timeout: float = 30,
    resolver: Callable = resolve_public,
    transport_factory: Callable = PinnedTransport,
) -> Fetched:
    async with asyncio.timeout(timeout):
        for hop in range(max_redirects + 1):
            host, port = validate_url(url, allowed_hosts)
            addresses = await resolver(host, port)
            # Validate injected/cached resolver results as well as system DNS.
            if not addresses or not all(public_ip(ip) for ip in addresses):
                raise UnsafeURL("Private or special-use destination")
            key = (asyncio.get_running_loop(), host)
            # Discard closed loops, retaining no IPs or personal URL values.
            for old in list(_locks):
                if old[0].is_closed():
                    del _locks[old]
            lock = _locks.setdefault(key, asyncio.Semaphore(2))
            async with lock:
                async with httpx.AsyncClient(
                    transport=transport_factory(host, addresses),
                    trust_env=False,
                    timeout=timeout,
                    follow_redirects=False,
                    headers={
                        "User-Agent": user_agent,
                        "Accept": ", ".join(sorted(content_types)),
                        "Accept-Encoding": "identity",
                    },
                ) as client:
                    async with client.stream("GET", url) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            if hop == max_redirects or not response.headers.get("location"):
                                raise UnsafeURL("Redirect limit exceeded")
                            next_url = urljoin(url, response.headers["location"])
                            if (
                                urlsplit(url).scheme == "https"
                                and urlsplit(next_url).scheme != "https"
                            ):
                                raise UnsafeURL("HTTPS redirects cannot downgrade transport")
                            url = next_url
                            continue
                        response.raise_for_status()
                        media = (
                            response.headers.get("content-type", "")
                            .split(";", 1)[0]
                            .strip()
                            .lower()
                        )
                        if media not in content_types:
                            raise UnsafeURL("Unexpected response content type")
                        if (
                            response.headers.get("content-encoding", "identity").lower()
                            != "identity"
                        ):
                            raise UnsafeURL("Compressed responses are not accepted")
                        length = response.headers.get("content-length")
                        if length and (not length.isdigit() or int(length) > max_bytes):
                            raise UnsafeURL("Response exceeds size limit")
                        body = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=65536):
                            if len(body) + len(chunk) > max_bytes:
                                raise UnsafeURL("Response exceeds size limit")
                            body.extend(chunk)
                        return Fetched(url, bytes(body), media)
    raise UnsafeURL("No complete response")
