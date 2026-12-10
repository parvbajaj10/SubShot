"""Optional headless screenshots (Playwright + Chromium).

Install with ``pip install "subshot[screenshots]"`` then ``playwright install chromium``.

Every page gets a fresh browser context (no shared cookies or storage between targets),
downloads and service workers are disabled, and navigation is time-boxed, so a hostile
page cannot persist anything or stall the run.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from pathlib import Path

from .models import Host

log = logging.getLogger("subshot")


class ScreenshotsUnavailable(RuntimeError):
    pass


def _best_url(host: Host) -> str | None:
    live = sorted(host.live, key=lambda r: (not r.url.startswith("https"), r.status or 999))
    ok = [r for r in live if r.status and r.status < 500]
    chosen = (ok or live or [None])[0]
    return chosen.final_url or chosen.url if chosen else None


async def capture(hosts: Iterable[Host], outdir: Path, concurrency: int = 4, timeout_ms: int = 15000) -> int:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise ScreenshotsUnavailable(
            'screenshots need Playwright: pip install "subshot[screenshots]" && playwright install chromium'
        ) from exc

    shots = outdir / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    targets = [(h, url) for h in hosts if (url := _best_url(h))]
    sem = asyncio.Semaphore(concurrency)
    taken = 0

    async with async_playwright() as p:  # pragma: no cover - needs a browser
        browser = await p.chromium.launch(args=["--disable-dev-shm-usage"])

        async def one(host: Host, url: str) -> None:
            nonlocal taken
            async with sem:
                context = await browser.new_context(
                    viewport={"width": 1280, "height": 800}, ignore_https_errors=True,
                    accept_downloads=False, service_workers="block",
                )
                page = await context.new_page()
                try:
                    await page.goto(url, timeout=timeout_ms, wait_until="load")
                    path = shots / f"{host.name}.png"  # names are validated hostnames
                    await page.screenshot(path=str(path))
                    host.screenshot = str(path.relative_to(outdir))
                    taken += 1
                except Exception as exc:  # noqa: BLE001 - one bad page must not stop the run
                    log.debug("screenshot failed for %s: %s", url, exc)
                finally:
                    await context.close()

        await asyncio.gather(*(one(h, u) for h, u in targets))
        await browser.close()
    return taken
