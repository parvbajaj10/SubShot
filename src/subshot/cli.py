"""Command-line interface."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from . import __version__
from .core import Options, run
from .names import Scope
from .report import write_csv, write_html, write_jsonl
from .sources import SOURCES

log = logging.getLogger("subshot")


def _ports(value: str) -> list[int]:
    ports = []
    for part in value.split(","):
        port = int(part)
        if not 0 < port < 65536:
            raise argparse.ArgumentTypeError(f"invalid port {port}")
        ports.append(port)
    return ports


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="subshot",
        description="Subdomain enumeration, HTTP probing, takeover detection and screenshots.",
        epilog="Only scan domains you own or are explicitly authorised to test.",
    )
    p.add_argument("domains", nargs="*", help="root domain(s), e.g. example.com")
    p.add_argument("-l", "--list", type=Path, help="file with one root domain per line")
    p.add_argument("-o", "--output", type=Path, help="output directory (hosts.jsonl, hosts.csv, report.html)")
    p.add_argument("-s", "--sources", default=",".join(SOURCES),
                   help=f"comma-separated passive sources (default: all of {', '.join(SOURCES)})")
    p.add_argument("-w", "--wordlist", type=Path, help="also brute force with this wordlist")
    p.add_argument("-r", "--resolvers", help="comma-separated DNS resolvers (default: system)")
    p.add_argument("-p", "--ports", type=_ports, default=[443, 80], help="ports to probe (default: 443,80)")
    p.add_argument("--scope", type=Path, help="scope file: *.example.com, exact hosts, !excluded")
    p.add_argument("-c", "--concurrency", type=int, default=50, help="concurrent HTTP requests (default: 50)")
    p.add_argument("-t", "--timeout", type=float, default=10.0, help="HTTP timeout in seconds (default: 10)")
    p.add_argument("--no-probe", action="store_true", help="enumerate and resolve only")
    p.add_argument("--screenshots", action="store_true", help="capture screenshots (needs the [screenshots] extra)")
    p.add_argument("--json", action="store_true", help="print JSON Lines to stdout")
    p.add_argument("-q", "--silent", action="store_true", help="print only hostnames (pipe-friendly)")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING if args.silent or args.json else logging.INFO,
        format="%(message)s", stream=sys.stderr,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # per-request logs are noise here
    domains = list(args.domains)
    if args.list:
        domains += [d.strip() for d in args.list.read_text().splitlines() if d.strip() and not d.startswith("#")]
    if not domains:
        build_parser().error("give at least one domain or --list")

    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    unknown = sorted(set(sources) - set(SOURCES))
    if unknown:
        build_parser().error(f"unknown source(s): {', '.join(unknown)}")

    opts = Options(
        domains=domains, sources=sources, wordlist=args.wordlist,
        nameservers=args.resolvers.split(",") if args.resolvers else None,
        ports=args.ports, concurrency=args.concurrency, timeout=args.timeout,
        probe=not args.no_probe, scope=Scope.from_file(args.scope) if args.scope else None,
    )
    hosts = asyncio.run(run(opts))

    if args.screenshots and args.output:
        from .screenshot import ScreenshotsUnavailable, capture
        try:
            taken = asyncio.run(capture(hosts, args.output.resolve()))
            log.info("captured %d screenshots", taken)
        except ScreenshotsUnavailable as exc:
            log.error("%s", exc)
            return 2
    elif args.screenshots:
        log.warning("--screenshots needs --output; skipping")

    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
        write_jsonl(hosts, args.output / "hosts.jsonl")
        write_csv(hosts, args.output / "hosts.csv")
        write_html(hosts, domains, args.output / "report.html")
        log.info("wrote %s", ", ".join(str(args.output / f) for f in ("hosts.jsonl", "hosts.csv", "report.html")))

    if args.json:
        for host in hosts:
            print(json.dumps(host.to_dict(), ensure_ascii=False))
    elif args.silent:
        for host in hosts:
            print(host.name)
    else:
        _print_table(hosts)
    return 0


def _print_table(hosts) -> None:
    live = [h for h in hosts if h.live]
    for host in hosts:
        r = sorted(host.live, key=lambda x: not x.url.startswith("https"))
        status = str(r[0].status) if r else "-"
        title = (r[0].title[:60] if r else "")
        flag = f"  [TAKEOVER? {host.takeover.service}, {host.takeover.confidence}]" if host.takeover else ""
        print(f"{status:>4}  {host.name:<45} {title}{flag}")
    takeovers = sum(1 for h in hosts if h.takeover)
    print(f"\n{len(hosts)} hosts, {len(live)} responding over HTTP, {takeovers} takeover lead(s)", file=sys.stderr)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
