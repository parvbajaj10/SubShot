"""Async DNS resolution, wildcard detection and wordlist brute force."""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Iterable
from typing import Protocol

import dns.asyncresolver
import dns.exception
import dns.resolver

from .models import DnsRecord


class Resolver(Protocol):
    async def resolve(self, name: str) -> DnsRecord: ...


class DnsPythonResolver:
    """dnspython-backed resolver. Follows the CNAME chain and records NXDOMAIN, which the
    takeover check needs (a CNAME whose target does not exist is the classic dangling
    record)."""

    def __init__(self, nameservers: list[str] | None = None, timeout: float = 4.0):
        self._r = dns.asyncresolver.Resolver(configure=nameservers is None)
        if nameservers:
            self._r.nameservers = nameservers
        self._r.lifetime = timeout
        self._r.timeout = timeout

    async def _query(self, name: str, rtype: str) -> list[str]:
        try:
            answer = await self._r.resolve(name, rtype, raise_on_no_answer=False)
        except dns.resolver.NoAnswer:
            return []
        return [r.to_text().rstrip(".") for r in answer] if answer.rrset else []

    async def resolve(self, name: str) -> DnsRecord:
        record = DnsRecord()
        try:
            current = name
            for _ in range(8):  # follow CNAME chain, bounded
                targets = await self._query(current, "CNAME")
                if not targets:
                    break
                record.cname.append(targets[0])
                current = targets[0]
            record.a = await self._query(name, "A")
            record.aaaa = await self._query(name, "AAAA")
        except dns.resolver.NXDOMAIN:
            record.nxdomain = True
        except (dns.exception.Timeout, dns.resolver.NoNameservers) as exc:
            record.error = type(exc).__name__
        if record.cname and not record.resolves and not record.nxdomain:
            # The name exists (it has a CNAME) but the target may not: check it directly.
            try:
                await self._query(record.cname[-1], "A")
            except dns.resolver.NXDOMAIN:
                record.nxdomain = True
            except dns.exception.DNSException:
                pass
        return record


async def resolve_all(resolver: Resolver, names: Iterable[str], concurrency: int = 100) -> dict[str, DnsRecord]:
    sem = asyncio.Semaphore(concurrency)

    async def one(name: str) -> tuple[str, DnsRecord]:
        async with sem:
            return name, await resolver.resolve(name)

    return dict(await asyncio.gather(*(one(n) for n in names)))


async def wildcard_ips(resolver: Resolver, domain: str, probes: int = 3) -> set[str]:
    """Resolve random labels; any answer means *.domain is a wildcard. Returns its IPs."""
    ips: set[str] = set()
    for _ in range(probes):
        record = await resolver.resolve(f"{secrets.token_hex(8)}.{domain}")
        ips.update(record.a + record.aaaa)
    return ips


def candidates_from_wordlist(words: Iterable[str], domain: str) -> list[str]:
    out = []
    for word in words:
        word = word.strip().lower().strip(".")
        if word and not word.startswith("#"):
            out.append(f"{word}.{domain}")
    return out
