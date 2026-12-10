"""The pipeline: passive enumeration -> optional brute force -> scope -> DNS -> HTTP ->
takeover analysis -> optional screenshots."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from . import __version__, takeover
from .models import Host
from .names import Scope, normalise_all
from .probe import probe_hosts
from .resolver import DnsPythonResolver, Resolver, candidates_from_wordlist, resolve_all, wildcard_ips
from .sources import SOURCES, run_sources

log = logging.getLogger("subshot")

USER_AGENT = f"subshot/{__version__} (+https://github.com/parvbajaj10/SubShot)"


@dataclass
class Options:
    domains: list[str]
    sources: list[str] = field(default_factory=lambda: list(SOURCES))
    wordlist: Path | None = None
    nameservers: list[str] | None = None
    ports: list[int] = field(default_factory=lambda: [443, 80])
    concurrency: int = 50
    dns_concurrency: int = 200
    timeout: float = 10.0
    probe: bool = True
    scope: Scope | None = None


def _client(timeout: float, verify: bool, concurrency: int) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=True,
        max_redirects=5,
        verify=verify,
        headers={"User-Agent": USER_AGENT},
        limits=httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency // 2),
    )


async def run(opts: Options, *, passive_client: httpx.AsyncClient | None = None,
              probe_client: httpx.AsyncClient | None = None, resolver: Resolver | None = None,
              progress: Callable[[str], None] = log.info) -> list[Host]:
    resolver = resolver or DnsPythonResolver(opts.nameservers)
    own_passive = passive_client is None
    own_probe = probe_client is None
    # Passive APIs are verified TLS. Targets are probed without verification on purpose:
    # recon has to see hosts with self-signed or expired certificates.
    passive_client = passive_client or _client(60, True, 10)
    probe_client = probe_client or _client(opts.timeout, False, opts.concurrency)
    hosts: dict[str, Host] = {}
    wildcard: dict[str, set[str]] = {}

    try:
        for domain in opts.domains:
            domain = domain.strip().lower().strip(".")
            hosts.setdefault(domain, Host(domain)).sources.add("input")

            results = await run_sources(passive_client, domain, opts.sources)
            for res in results:
                names = normalise_all(res.names, domain)
                for name in names:
                    hosts.setdefault(name, Host(name)).sources.add(res.source)
                status = f"error: {res.error}" if res.error else f"{len(names)} names"
                progress(f"[{domain}] {res.source}: {status}")

            if opts.wordlist:
                wildcard[domain] = await wildcard_ips(resolver, domain)
                if wildcard[domain]:
                    progress(f"[{domain}] wildcard DNS detected ({', '.join(sorted(wildcard[domain]))}); "
                             "brute-force hits on those IPs are discarded")
                words = opts.wordlist.read_text(encoding="utf-8", errors="ignore").splitlines()
                candidates = [c for c in candidates_from_wordlist(words, domain) if c not in hosts]
                progress(f"[{domain}] brute forcing {len(candidates)} candidates")
                brute = await resolve_all(resolver, candidates, opts.dns_concurrency)
                kept = 0
                for name, record in brute.items():
                    ips = set(record.a + record.aaaa)
                    if (record.resolves or record.cname) and not (ips and ips <= wildcard[domain]):
                        hosts.setdefault(name, Host(name)).sources.add("bruteforce")
                        hosts[name].dns = record
                        kept += 1
                progress(f"[{domain}] brute force found {kept} new names")

        if opts.scope:
            before = len(hosts)
            hosts = {n: h for n, h in hosts.items() if opts.scope.allows(n)}
            progress(f"scope: kept {len(hosts)} of {before} names")

        pending = [n for n, h in hosts.items() if h.dns is None]
        progress(f"resolving {len(pending)} names")
        for name, record in (await resolve_all(resolver, pending, opts.dns_concurrency)).items():
            hosts[name].dns = record

        for host in hosts.values():
            root = next((d for d in opts.domains if host.name == d or host.name.endswith("." + d)), "")
            ips = set(host.dns.a + host.dns.aaaa) if host.dns else set()
            host.wildcard = bool(ips and wildcard.get(root) and ips <= wildcard[root])

        resolving = [h for h in hosts.values() if h.dns and (h.dns.resolves or h.dns.cname)]
        if opts.probe:
            progress(f"probing {len(resolving)} hosts on ports {', '.join(map(str, opts.ports))}")
            await probe_hosts(probe_client, [h for h in resolving if h.dns.resolves], opts.ports, opts.concurrency)

        for host in resolving:
            host.takeover = takeover.check(host)
    finally:
        if own_passive:
            await passive_client.aclose()
        if own_probe:
            await probe_client.aclose()

    return sorted(hosts.values(), key=lambda h: (h.takeover is None, not h.live, h.name))
