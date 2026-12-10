"""Hostname normalisation and scope filtering."""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterable
from pathlib import Path

_LABEL = re.compile(r"^(?!-)[a-z0-9_-]{1,63}(?<!-)$")


def normalise(candidate: str, root: str) -> str | None:
    """Return a clean in-domain hostname, or None if it is junk or out of domain.

    Handles what passive sources actually return: wildcard entries (``*.a.example.com``),
    trailing dots, upper case, ``user@host`` strings from certificate SANs, ports and
    URL fragments.
    """
    name = candidate.strip().lower()
    if not name:
        return None
    if "://" in name:
        name = name.split("://", 1)[1]
    name = name.split("/", 1)[0].split("@")[-1].split(":", 1)[0]
    while name.startswith("*."):
        name = name[2:]
    name = name.strip(".")
    root = root.strip(".").lower()
    if name != root and not name.endswith("." + root):
        return None
    if len(name) > 253 or not all(_LABEL.match(label) for label in name.split(".")):
        return None
    return name


def normalise_all(candidates: Iterable[str], root: str) -> set[str]:
    out = set()
    for c in candidates:
        for part in re.split(r"[\s,]+", c):
            name = normalise(part, root)
            if name:
                out.add(name)
    return out


class Scope:
    """In-scope / out-of-scope rules in the format bug bounty programs publish.

    One pattern per line. ``*.example.com`` matches subdomains, ``example.com`` matches
    exactly, a leading ``!`` excludes. Exclusions win. With no include rules, everything
    not excluded is in scope.
    """

    def __init__(self, rules: Iterable[str] = ()):
        self.include: list[str] = []
        self.exclude: list[str] = []
        for raw in rules:
            rule = raw.split("#", 1)[0].strip().lower()
            if not rule:
                continue
            (self.exclude if rule.startswith("!") else self.include).append(rule.lstrip("!"))

    @classmethod
    def from_file(cls, path: str | Path) -> Scope:
        return cls(Path(path).read_text(encoding="utf-8").splitlines())

    @staticmethod
    def _match(name: str, pattern: str) -> bool:
        if pattern.startswith("*."):
            return name.endswith(pattern[1:]) or fnmatch.fnmatch(name, pattern)
        return fnmatch.fnmatch(name, pattern)

    def allows(self, name: str) -> bool:
        if any(self._match(name, p) for p in self.exclude):
            return False
        return not self.include or any(self._match(name, p) for p in self.include)
