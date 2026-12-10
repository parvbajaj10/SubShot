"""Passive subdomain sources. None of them need an API key.

Each source is an async function ``(client, domain) -> Iterable[str]`` that returns raw
candidate names. Normalisation and de-duplication happen centrally, so a source only has
to know how to parse its own response. A failing source never fails the run: the error is
reported and the other sources carry on.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

log = logging.getLogger("subshot")

SourceFn = Callable[[httpx.AsyncClient, str], Awaitable[Iterable[str]]]


async def crtsh(client: httpx.AsyncClient, domain: str) -> Iterable[str]:
    """Certificate Transparency logs via crt.sh."""
    r = await client.get("https://crt.sh/", params={"q": f"%.{domain}", "output": "json"}, timeout=60)
    r.raise_for_status()
    names: list[str] = []
    for entry in r.json():
        names.extend(str(entry.get("name_value", "")).splitlines())
        names.append(str(entry.get("common_name", "")))
    return names


async def certspotter(client: httpx.AsyncClient, domain: str) -> Iterable[str]:
    """Certificate Transparency via SSLMate Cert Spotter (unauthenticated tier)."""
    r = await client.get(
        "https://api.certspotter.com/v1/issuances",
        params={"domain": domain, "include_subdomains": "true", "expand": "dns_names"},
    )
    r.raise_for_status()
    return [name for item in r.json() for name in item.get("dns_names", [])]


async def wayback(client: httpx.AsyncClient, domain: str) -> Iterable[str]:
    """Hosts seen in Internet Archive captures."""
    r = await client.get(
        "https://web.archive.org/cdx/search/cdx",
        params={"url": f"*.{domain}/*", "output": "json", "fl": "original", "collapse": "urlkey"},
        timeout=90,
    )
    r.raise_for_status()
    rows = r.json() if r.text.strip() else []
    return [urlsplit(row[0]).hostname or "" for row in rows[1:] if row]


async def hackertarget(client: httpx.AsyncClient, domain: str) -> Iterable[str]:
    """HackerTarget host search (rate limited without a key)."""
    r = await client.get("https://api.hackertarget.com/hostsearch/", params={"q": domain})
    r.raise_for_status()
    if "API count exceeded" in r.text or r.text.startswith("error"):
        raise RuntimeError(r.text.strip()[:80])
    return [line.split(",", 1)[0] for line in r.text.splitlines()]


async def alienvault(client: httpx.AsyncClient, domain: str) -> Iterable[str]:
    """AlienVault OTX passive DNS."""
    r = await client.get(f"https://otx.alienvault.com/api/v1/indicators/domain/{domain}/passive_dns")
    r.raise_for_status()
    return [entry.get("hostname", "") for entry in r.json().get("passive_dns", [])]


async def anubis(client: httpx.AsyncClient, domain: str) -> Iterable[str]:
    """Anubis subdomain database (jldc.me)."""
    r = await client.get(f"https://jldc.me/anubis/subdomains/{domain}")
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else []


SOURCES: dict[str, SourceFn] = {
    "crtsh": crtsh,
    "certspotter": certspotter,
    "wayback": wayback,
    "hackertarget": hackertarget,
    "alienvault": alienvault,
    "anubis": anubis,
}


@dataclass
class SourceResult:
    source: str
    names: list[str]
    error: str | None = None


async def run_sources(client: httpx.AsyncClient, domain: str, names: Iterable[str],
                      retries: int = 1) -> list[SourceResult]:
    async def one(name: str) -> SourceResult:
        fn = SOURCES[name]
        last_error = ""
        for attempt in range(retries + 1):
            try:
                found = list(await fn(client, domain))
                return SourceResult(name, found)
            except (httpx.HTTPError, ValueError, RuntimeError, KeyError, TypeError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"[:160]
                if attempt < retries:
                    await asyncio.sleep(1.5 * (attempt + 1))
        log.warning("source %s failed: %s", name, last_error)
        return SourceResult(name, [], last_error)

    return list(await asyncio.gather(*(one(n) for n in names)))
