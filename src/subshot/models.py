"""Data types that flow through the pipeline: enumerate -> resolve -> probe -> report."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class DnsRecord:
    a: list[str] = field(default_factory=list)
    aaaa: list[str] = field(default_factory=list)
    cname: list[str] = field(default_factory=list)  # full chain, first hop first
    nxdomain: bool = False
    error: str | None = None

    @property
    def resolves(self) -> bool:
        return bool(self.a or self.aaaa)


@dataclass
class HttpResult:
    url: str
    status: int | None = None
    title: str = ""
    server: str = ""
    tech: list[str] = field(default_factory=list)
    content_length: int | None = None
    final_url: str | None = None
    redirects: list[str] = field(default_factory=list)
    body_hash: str | None = None
    error: str | None = None
    body_sample: str = field(default="", repr=False)  # used for takeover matching, not reported


@dataclass
class Takeover:
    service: str
    confidence: str  # "high" (fingerprint matched) or "potential" (dangling CNAME)
    reason: str
    reference: str = ""


@dataclass
class Host:
    name: str
    sources: set[str] = field(default_factory=set)
    dns: DnsRecord | None = None
    http: list[HttpResult] = field(default_factory=list)
    takeover: Takeover | None = None
    screenshot: str | None = None
    wildcard: bool = False

    @property
    def live(self) -> list[HttpResult]:
        return [r for r in self.http if r.status is not None]

    def to_dict(self) -> dict[str, Any]:
        data = {
            "host": self.name,
            "sources": sorted(self.sources),
            "a": self.dns.a if self.dns else [],
            "aaaa": self.dns.aaaa if self.dns else [],
            "cname": self.dns.cname if self.dns else [],
            "http": [
                {k: v for k, v in asdict(r).items() if k != "body_sample"} for r in self.http
            ],
            "takeover": asdict(self.takeover) if self.takeover else None,
            "screenshot": self.screenshot,
        }
        return data
