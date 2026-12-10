# SubShot

[![CI](https://github.com/parvbajaj10/SubShot/actions/workflows/ci.yml/badge.svg)](https://github.com/parvbajaj10/SubShot/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Attack-surface recon in one async pass:** passive subdomain enumeration from six keyless
sources, optional wordlist brute force with wildcard filtering, DNS resolution with full CNAME
chains, HTTP(S) probing with light tech fingerprinting, subdomain-takeover detection, optional
screenshots, and a self-contained HTML report you can hand to an engineering team.

```text
$ subshot example.com -o out/
[example.com] crtsh: 6 names
[example.com] certspotter: 2 names
resolving 7 names
probing 2 hosts on ports 443, 80

 200  example.com                                   Example Domain
 200  www.example.com                               Example Domain
   -  dev.example.com
   -  m.example.com
   -  products.example.com
   -  support.example.com

7 hosts, 2 responding over HTTP, 0 takeover lead(s)
```

`out/` then holds `hosts.jsonl` (one record per host, for piping into other tools),
`hosts.csv` (for spreadsheets) and `report.html` (a filterable gallery, with screenshots when
`--screenshots` is on).

> **Authorisation.** Passive enumeration only queries public datasets, but probing,
> brute forcing and screenshots send traffic to the target. Run them only against assets you
> own or are explicitly authorised to test, and respect the program's scope (`--scope`).

## Why

Recon for a bug bounty program or an internal attack-surface review usually means chaining
four or five tools (an enumerator, a resolver, a prober, a takeover checker, a screenshotter)
and gluing their outputs together. SubShot runs the whole chain on one data model, so every
host in the report carries where it was found, what it resolves to, what it serves and whether
its DNS is dangling.

It targets two workflows: **bug bounty recon** (scope files, pipe-friendly output) and
**internal AppSec reviews** of an organisation's own footprint (the HTML report can be attached
to a ticket for the owning team).

## Features

| Stage | What it does |
|---|---|
| Passive enumeration | crt.sh, Cert Spotter (Certificate Transparency), Wayback Machine, HackerTarget, AlienVault OTX, Anubis. No API keys. Sources run concurrently, retry once, and a failing source is reported without failing the run. |
| Normalisation | Cleans what sources really return: `*.` wildcard entries, SANs with `user@`, URLs, ports, trailing dots, upper case, invalid labels. Out-of-domain names are dropped. |
| Brute force (`-w`) | Resolves wordlist candidates concurrently. Detects wildcard DNS by resolving random labels and discards hits that land only on wildcard IPs. |
| Scope (`--scope`) | Program-style rules: `*.example.com`, exact hosts, `!excluded.example.com`. Exclusions win. Applied before any traffic is sent to a host. |
| DNS | A, AAAA and the full CNAME chain (bounded), plus NXDOMAIN on the final CNAME target. |
| HTTP probing | HTTPS and HTTP on configurable ports: status, title, server, redirect chain, content length, body hash (to spot identical default pages) and tech hints from headers, cookies and body markers. Bodies are capped at 256 KB. |
| Takeover detection | Dangling CNAMEs (target NXDOMAIN) and unclaimed-resource fingerprints for S3, Azure, Elastic Beanstalk, GitHub Pages, Heroku, Shopify, Bitbucket, Ghost, Pantheon, Surge, WordPress.com, ReadMe, Fastly, Webflow and more. Services with documented preconditions are labelled `edge`. |
| Screenshots (`--screenshots`) | Headless Chromium via Playwright, one isolated browser context per target. |
| Reports | JSON Lines, CSV and HTML. |

## Install

```bash
pipx install git+https://github.com/parvbajaj10/SubShot
# screenshots (optional)
pipx inject subshot playwright && playwright install chromium
```

## Usage

```bash
subshot example.com                              # enumerate, resolve, probe, check takeovers
subshot example.com -o out/ --screenshots        # plus screenshots and the HTML report
subshot -l roots.txt --scope scope.txt -o out/   # several roots, program scope enforced
subshot example.com -w words.txt -r 1.1.1.1,8.8.8.8
subshot example.com -p 443,80,8443,8080 -c 100
subshot example.com --no-probe -q                # passive names only, one per line
subshot example.com --json | jq 'select(.takeover)'
```

Takeover results are leads: confirm each one by hand (does the provider let you claim that
name?) before reporting it. The fingerprint list is a curated subset of the community-maintained
[can-i-take-over-xyz](https://github.com/EdOverflow/can-i-take-over-xyz).

## Design

```text
 roots ──> sources.py ──> names.py ──> resolver.py ──> probe.py ──> takeover.py ──> report.py
          (6 passive      normalise,   A/AAAA/CNAME,   status, title, CNAME + body    JSONL, CSV,
           APIs, async)   scope        wildcard, brute redirects, tech  fingerprints   HTML
                                                            │
                                                     screenshot.py (optional)
```

All network I/O is `asyncio` with explicit concurrency limits (`-c` for HTTP, a separate pool
for DNS). The resolver and HTTP clients are injected into the pipeline, which is how the test
suite runs the entire flow offline with a fake resolver and `httpx.MockTransport`.

### Security of the tool itself

Recon tools ingest attacker-controlled data, so SubShot treats it that way:

- **The HTML report is not an XSS sink.** Page titles, server headers and redirect targets are
  chosen by whoever controls the host. Every field is HTML-escaped, only `http(s)` URLs become
  links, and the report carries a Content Security Policy (`default-src 'none'`) whose only
  allowed script is the report's own, pinned by SHA-256. A test feeds it `<script>`,
  `onerror` and `javascript:` payloads.
- **CSV formula injection is neutralised.** Cells starting with `= + - @` get a leading quote,
  so a malicious title cannot run a formula when the CSV is opened in a spreadsheet.
- **Screenshots are isolated.** Fresh browser context per target, downloads and service workers
  disabled, hard navigation timeout.
- **Passive APIs use verified TLS; targets do not.** Probing deliberately skips certificate
  verification so hosts with expired or self-signed certificates are still seen, while the
  third-party data sources stay on verified connections.
- **Bounded work.** Response bodies are capped, redirect depth is limited and CNAME chains are
  followed at most eight hops.

## Limitations

- Keyless sources are rate limited. HackerTarget and AlienVault in particular refuse on large or
  repeated runs; SubShot reports that and carries on.
- No port scanning: probing covers the ports you list.
- Tech detection is intentionally shallow (headers, cookies, a few body markers).

## Development

```bash
pip install -e ".[dev]"
pytest          # 37 tests, fully offline: fake resolver + httpx.MockTransport
ruff check src tests
```

## History

SubShot started in 2021 as a PyQt5 desktop app that wrapped existing scripts (search-engine
scraping, a port prober and a Ruby takeover checker) behind a GUI, and won 2nd place at
Technovation. Version 2 is a ground-up rewrite as an async, tested CLI; none of the original
code or wrapped third-party scripts remain. The v1 code is in the git history.

## License

MIT. See [LICENSE](LICENSE).
