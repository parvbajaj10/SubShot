"""HTTP(S) probing: status, title, server, redirects, light tech fingerprinting."""

from __future__ import annotations

import asyncio
import hashlib
import html
import re
from collections.abc import Iterable

import httpx

from .models import Host, HttpResult

_TITLE = re.compile(rb"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
MAX_BODY = 256 * 1024

# Header / cookie / body markers. Deliberately small: enough to triage, not a Wappalyzer clone.
TECH_HEADERS = {
    "cf-ray": "Cloudflare",
    "x-amz-cf-id": "Amazon CloudFront",
    "x-served-by": "Fastly",
    "x-vercel-id": "Vercel",
    "x-nf-request-id": "Netlify",
    "x-github-request-id": "GitHub Pages",
    "x-azure-ref": "Azure Front Door",
    "x-goog-generation": "Google Cloud Storage",
    "x-amz-bucket-region": "Amazon S3",
    "x-kong-proxy-latency": "Kong",
}
TECH_COOKIES = {"PHPSESSID": "PHP", "JSESSIONID": "Java", "ASP.NET_SessionId": "ASP.NET",
                "laravel_session": "Laravel", "csrftoken": "Django", "_rails_session": "Rails"}
TECH_BODY = {
    rb"wp-content/": "WordPress",
    rb"/_next/static/": "Next.js",
    rb"__NUXT__": "Nuxt",
    rb"ng-version=": "Angular",
    rb"data-reactroot|__REACT_DEVTOOLS": "React",
    rb"Swagger UI": "Swagger UI",
    rb"<title>Grafana</title>": "Grafana",
    rb"Jenkins</title>|X-Jenkins": "Jenkins",
    rb"kibana": "Kibana",
}


def extract_title(body: bytes) -> str:
    m = _TITLE.search(body)
    if not m:
        return ""
    text = m.group(1).decode("utf-8", "replace")
    return html.unescape(re.sub(r"\s+", " ", text)).strip()[:200]


def fingerprint(response: httpx.Response, body: bytes) -> list[str]:
    found: set[str] = set()
    headers = {k.lower(): v for k, v in response.headers.items()}
    for header, tech in TECH_HEADERS.items():
        if header in headers:
            found.add(tech)
    if powered := headers.get("x-powered-by"):
        found.add(powered.split(";")[0].strip()[:40])
    for cookie, tech in TECH_COOKIES.items():
        if cookie.lower() in headers.get("set-cookie", "").lower():
            found.add(tech)
    for pattern, tech in TECH_BODY.items():
        if re.search(pattern, body, re.IGNORECASE):
            found.add(tech)
    return sorted(found)


async def fetch(client: httpx.AsyncClient, url: str) -> HttpResult:
    result = HttpResult(url=url)
    try:
        async with client.stream("GET", url) as response:
            body = b""
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) >= MAX_BODY:
                    break
        result.status = response.status_code
        result.title = extract_title(body)
        result.server = response.headers.get("server", "")[:80]
        result.tech = fingerprint(response, body)
        length = response.headers.get("content-length")
        result.content_length = int(length) if length and length.isdigit() else len(body)
        result.final_url = str(response.url)
        result.redirects = [str(r.headers.get("location", "")) for r in response.history]
        result.body_hash = hashlib.sha256(body).hexdigest()[:16]
        result.body_sample = body[:64 * 1024].decode("utf-8", "replace")
    except httpx.HTTPError as exc:
        result.error = type(exc).__name__
    return result


def urls_for(host: str, ports: Iterable[int]) -> list[str]:
    urls = []
    for port in ports:
        if port == 443:
            urls.append(f"https://{host}/")
        elif port == 80:
            urls.append(f"http://{host}/")
        else:
            scheme = "https" if str(port).endswith("443") else "http"
            urls.append(f"{scheme}://{host}:{port}/")
    return urls


async def probe_hosts(client: httpx.AsyncClient, hosts: Iterable[Host], ports: Iterable[int],
                      concurrency: int = 50) -> None:
    sem = asyncio.Semaphore(concurrency)
    ports = list(ports)

    async def one(host: Host, url: str) -> None:
        async with sem:
            host.http.append(await fetch(client, url))

    await asyncio.gather(*(one(h, u) for h in hosts for u in urls_for(h.name, ports)))
    for h in hosts:
        h.http.sort(key=lambda r: r.url)
