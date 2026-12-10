"""Report writers: JSON Lines, CSV and a self-contained HTML gallery.

Page titles, server headers and redirect targets are attacker-controlled: anyone who owns
a subdomain decides what its <title> says. A recon report is therefore a stored-XSS sink.
The HTML writer escapes every field, only links http(s) URLs, and ships a Content Security
Policy that allows nothing but the report's own script, pinned by its SHA-256 hash.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import html
import json
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .models import Host


def write_jsonl(hosts: Iterable[Host], path: Path) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for host in hosts:
            fh.write(json.dumps(host.to_dict(), ensure_ascii=False) + "\n")


CSV_FIELDS = ["host", "status", "title", "url", "server", "tech", "a", "cname", "takeover", "sources"]


def _primary(host: Host):
    live = sorted(host.live, key=lambda r: (not r.url.startswith("https"), r.url))
    return live[0] if live else None


def write_csv(hosts: Iterable[Host], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for host in hosts:
            r = _primary(host)
            row = {
                "host": host.name,
                "status": r.status if r else "",
                "title": r.title if r else "",
                "url": (r.final_url or r.url) if r else "",
                "server": r.server if r else "",
                "tech": ";".join(r.tech) if r else "",
                "a": ";".join(host.dns.a) if host.dns else "",
                "cname": ";".join(host.dns.cname) if host.dns else "",
                "takeover": f"{host.takeover.service} ({host.takeover.confidence})" if host.takeover else "",
                "sources": ";".join(sorted(host.sources)),
            }
            # Neutralise spreadsheet formula injection (titles are attacker-controlled).
            writer.writerow({k: ("'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v)
                             for k, v in row.items()})


_SCRIPT = """
const q = document.getElementById('q'), live = document.getElementById('live'),
      tko = document.getElementById('tko'), rows = [...document.querySelectorAll('tbody tr')];
function apply() {
  const needle = q.value.toLowerCase();
  let shown = 0;
  for (const row of rows) {
    const ok = row.textContent.toLowerCase().includes(needle)
      && (!live.checked || row.dataset.live === '1')
      && (!tko.checked || row.dataset.takeover === '1');
    row.hidden = !ok; if (ok) shown++;
  }
  document.getElementById('count').textContent = shown + ' / ' + rows.length;
}
for (const el of [q, live, tko]) el.addEventListener('input', apply);
apply();
""".strip()

_STYLE = """
body{font:14px/1.45 -apple-system,Segoe UI,Roboto,sans-serif;margin:0;color:#1d2330;background:#f6f7f9}
header{padding:20px 28px;background:#111827;color:#f9fafb}
header h1{margin:0 0 4px;font-size:20px} header p{margin:0;color:#9ca3af}
.stats{display:flex;gap:24px;margin-top:12px} .stats b{font-size:18px;display:block;color:#fff}
.bar{display:flex;gap:16px;align-items:center;padding:12px 28px;background:#fff;border-bottom:1px solid #e5e7eb;position:sticky;top:0}
.bar input[type=search]{flex:1;max-width:420px;padding:7px 10px;border:1px solid #d1d5db;border-radius:6px}
table{border-collapse:collapse;width:100%;background:#fff} th,td{padding:10px 12px;border-bottom:1px solid #eef0f3;vertical-align:top;text-align:left}
th{font-size:12px;text-transform:uppercase;color:#6b7280;background:#fafafa}
td.shot img{width:240px;border:1px solid #e5e7eb;border-radius:4px;display:block}
.muted{color:#6b7280;font-size:12px} .tag{display:inline-block;background:#eef2ff;color:#3730a3;border-radius:4px;padding:1px 6px;margin:1px;font-size:12px}
.s2{color:#047857;font-weight:600}.s3{color:#1d4ed8;font-weight:600}.s4{color:#b45309;font-weight:600}.s5{color:#b91c1c;font-weight:600}
.tko{background:#fee2e2;color:#991b1b;border-radius:4px;padding:2px 6px;font-weight:600;font-size:12px}
.tko.potential,.tko.edge{background:#fef3c7;color:#92400e}
""".strip()


def _e(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _safe_href(url: str | None) -> str | None:
    return url if url and url.lower().startswith(("http://", "https://")) else None


def _row(host: Host) -> str:
    r = _primary(host)
    shot = f'<img loading="lazy" src="{_e(host.screenshot)}" alt="">' if host.screenshot else '<span class="muted">no screenshot</span>'
    if r:
        href = _safe_href(r.final_url or r.url)
        link = f'<a href="{_e(href)}" rel="noreferrer noopener" target="_blank">{_e(host.name)}</a>' if href else _e(host.name)
        status = f'<span class="s{str(r.status)[0]}">{_e(r.status)}</span>'
        title = _e(r.title) or '<span class="muted">(no title)</span>'
        tech = "".join(f'<span class="tag">{_e(t)}</span>' for t in r.tech)
        server = f'<div class="muted">{_e(r.server)}</div>' if r.server else ""
        others = [x for x in host.live if x is not r]
        extra = "".join(f'<div class="muted">{_e(x.url)} &rarr; {_e(x.status)}</div>' for x in others)
    else:
        link, status, title, tech, server, extra = _e(host.name), '<span class="muted">-</span>', "", "", "", ""
    dns = host.dns
    ips = _e(", ".join((dns.a + dns.aaaa)[:4])) if dns else ""
    cname = f'<div class="muted">CNAME {_e(" -> ".join(dns.cname))}</div>' if dns and dns.cname else ""
    tko = ""
    if host.takeover:
        t = host.takeover
        tko = f'<div><span class="tko {_e(t.confidence)}">takeover: {_e(t.service)} ({_e(t.confidence)})</span></div><div class="muted">{_e(t.reason)}</div>'
    return (
        f'<tr data-live="{1 if r else 0}" data-takeover="{1 if host.takeover else 0}">'
        f'<td class="shot">{shot}</td>'
        f"<td>{link}{server}{extra}<div class=\"muted\">{_e(', '.join(sorted(host.sources)))}</div></td>"
        f"<td>{status}</td><td>{title}{tko}</td><td>{tech}</td><td>{ips}{cname}</td></tr>"
    )


def render_html(hosts: list[Host], domains: list[str]) -> str:
    script_hash = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
    csp = (f"default-src 'none'; img-src 'self' file: data:; style-src 'unsafe-inline'; "
           f"script-src 'sha256-{script_hash}'; base-uri 'none'; form-action 'none'")
    live = sum(1 for h in hosts if h.live)
    takeovers = sum(1 for h in hosts if h.takeover)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rows = "\n".join(_row(h) for h in hosts)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="referrer" content="no-referrer">
<title>SubShot report: {_e(", ".join(domains))}</title>
<style>{_STYLE}</style></head>
<body>
<header><h1>SubShot report: {_e(", ".join(domains))}</h1>
<p>Generated {generated} by subshot {__version__}</p>
<div class="stats"><div><b>{len(hosts)}</b>hosts</div><div><b>{live}</b>responding over HTTP</div><div><b>{takeovers}</b>takeover leads</div></div></header>
<div class="bar"><input id="q" type="search" placeholder="Filter by host, title, tech, IP..." autofocus>
<label><input id="live" type="checkbox"> live only</label>
<label><input id="tko" type="checkbox"> takeover leads only</label>
<span id="count" class="muted"></span></div>
<table><thead><tr><th>Screenshot</th><th>Host</th><th>Status</th><th>Title</th><th>Tech</th><th>DNS</th></tr></thead>
<tbody>
{rows}
</tbody></table>
<script>{_SCRIPT}</script>
</body></html>
"""


def write_html(hosts: list[Host], domains: list[str], path: Path) -> None:
    path.write_text(render_html(hosts, domains), encoding="utf-8")
