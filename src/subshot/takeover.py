"""Subdomain takeover detection.

A takeover is possible when a DNS record points at a third-party service (via CNAME) and
the resource on that service no longer exists, so anyone can claim it and serve content on
the victim's hostname. Detection uses two signals:

1. the CNAME target is NXDOMAIN (dangling record), and/or
2. the HTTP response contains the service's "unclaimed resource" fingerprint.

Fingerprints are a curated subset of the community list maintained at
https://github.com/EdOverflow/can-i-take-over-xyz. Services change their behaviour, so
every result is a lead to verify manually, never proof. "edge" marks services where the
community has documented extra preconditions (for example domain verification).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Host, Takeover

REF = "https://github.com/EdOverflow/can-i-take-over-xyz"


@dataclass(frozen=True)
class Service:
    name: str
    cnames: tuple[str, ...]
    fingerprint: str | None = None
    nxdomain: bool = False
    edge: bool = False


SERVICES: tuple[Service, ...] = (
    Service("Amazon S3", (r"re:(^|\.)s3([.-][a-z0-9-]+)*\.amazonaws\.com$",), "The specified bucket does not exist"),
    Service("AWS Elastic Beanstalk", ("elasticbeanstalk.com",), nxdomain=True),
    Service("Microsoft Azure", (
        "cloudapp.net", "cloudapp.azure.com", "azurewebsites.net", "blob.core.windows.net",
        "azure-api.net", "azureedge.net", "azurecontainer.io", "trafficmanager.net",
        "azurefd.net", "azurestaticapps.net", "database.windows.net", "servicebus.windows.net",
    ), nxdomain=True),
    Service("Bitbucket", ("bitbucket.io",), "Repository not found"),
    Service("Ghost", ("ghost.io",), "Failed to resolve DNS path for this host"),
    Service("Pantheon", ("pantheonsite.io",), "The gods are wise, but do not know of the site which you seek"),
    Service("Surge.sh", ("surge.sh",), "project not found"),
    Service("WordPress.com", ("wordpress.com",), "Do you want to register"),
    Service("ReadMe", ("readme.io",), "Project doesnt exist... yet!"),
    Service("Agile CRM", ("agilecrm.com",), "Sorry, this page is no longer available."),
    Service("Strikingly", ("strikinglydns.com",), "PAGE NOT FOUND."),
    Service("GitHub Pages", ("github.io",), "There isn't a GitHub Pages site here.", edge=True),
    Service("Heroku", ("herokuapp.com", "herokudns.com", "herokussl.com"), "No such app", edge=True),
    Service("Shopify", ("myshopify.com",), "Sorry, this shop is currently unavailable.", edge=True),
    Service("Fastly", ("fastly.net",), "Fastly error: unknown domain", edge=True),
    Service("Tumblr", ("domains.tumblr.com",), "Whatever you were looking for doesn't currently exist at this address", edge=True),
    Service("Webflow", ("proxy.webflow.com", "proxy-ssl.webflow.com"), "The page you are looking for doesn't exist or has been moved", edge=True),
    Service("Unbounce", ("unbouncepages.com",), "The requested URL was not found on this server", edge=True),
)


def _matches(target: str, patterns: tuple[str, ...]) -> bool:
    """Suffix match on a label boundary; patterns prefixed with ``re:`` are regexes."""
    target = target.lower().rstrip(".")
    for p in patterns:
        if p.startswith("re:"):
            if re.search(p[3:], target):
                return True
        elif target == p or target.endswith("." + p):
            return True
    return False


def check(host: Host) -> Takeover | None:
    record = host.dns
    if not record or not record.cname:
        return None
    bodies = [r.body_sample for r in host.http if r.body_sample]

    for service in SERVICES:
        if not any(_matches(c, service.cnames) for c in record.cname):
            continue
        confidence = "edge" if service.edge else "high"
        if service.nxdomain and record.nxdomain:
            return Takeover(service.name, confidence,
                            f"CNAME {record.cname[-1]} does not resolve (NXDOMAIN)", REF)
        if service.fingerprint and any(service.fingerprint.lower() in b.lower() for b in bodies):
            return Takeover(service.name, confidence,
                            f"response contains unclaimed-resource fingerprint: {service.fingerprint!r}", REF)

    if record.nxdomain:
        return Takeover("unknown", "potential",
                        f"dangling CNAME: {host.name} -> {record.cname[-1]} (NXDOMAIN)", REF)
    return None
