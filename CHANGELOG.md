# Changelog

## 2.0.0

Complete rewrite as an async Python CLI and library.

- Six keyless passive sources, run concurrently with retries and per-source error reporting.
- Wordlist brute force with wildcard-DNS filtering; program-style scope files.
- DNS with full CNAME chains and NXDOMAIN tracking; HTTP(S) probing with redirects, titles and tech hints.
- Subdomain takeover detection (dangling CNAMEs + 18 service fingerprints).
- Optional Playwright screenshots in isolated contexts.
- JSON Lines, CSV (formula-injection safe) and HTML (escaped, CSP hash-pinned) reports.

## 1.0 (2021)

PyQt5 desktop GUI wrapping third-party enumeration, probing and takeover scripts.
