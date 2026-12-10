from __future__ import annotations

import httpx
import pytest

from subshot.models import DnsRecord


class FakeResolver:
    """Dict-backed resolver. Unknown names are NXDOMAIN; '*' entries model wildcard DNS."""

    def __init__(self, records: dict[str, DnsRecord], wildcard: DnsRecord | None = None):
        self.records = records
        self.wildcard = wildcard
        self.queries: list[str] = []

    async def resolve(self, name: str) -> DnsRecord:
        self.queries.append(name)
        if name in self.records:
            return self.records[name]
        if self.wildcard is not None:
            return self.wildcard
        return DnsRecord(nxdomain=True)


def mock_client(routes: dict[str, httpx.Response | Exception], default_status: int = 404) -> httpx.AsyncClient:
    """Route on 'host/path' (path without query); a value may be an exception to raise."""

    def handler(request: httpx.Request) -> httpx.Response:
        key = f"{request.url.host}{request.url.path}"
        hit = routes.get(key) or routes.get(request.url.host)
        if isinstance(hit, Exception):
            raise hit
        if hit is None:
            return httpx.Response(default_status, text="not found")
        return hit

    return httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)


@pytest.fixture
def fake_resolver():
    return FakeResolver
