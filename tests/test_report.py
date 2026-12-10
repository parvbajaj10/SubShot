import csv
import json

from subshot.models import DnsRecord, Host, HttpResult, Takeover
from subshot.report import render_html, write_csv, write_jsonl

EVIL = '<script>alert(1)</script>"><img src=x onerror=alert(2)>'


def _hosts():
    evil = Host("evil.example.com", sources={"crtsh"}, dns=DnsRecord(a=["1.2.3.4"]))
    evil.http = [HttpResult(url="https://evil.example.com/", status=200, title=EVIL, server=EVIL,
                            final_url="javascript:alert(3)", body_sample="secret body")]
    dangling = Host("old.example.com", sources={"wayback"},
                    dns=DnsRecord(cname=["old.azurewebsites.net"], nxdomain=True))
    dangling.takeover = Takeover("Microsoft Azure", "high", "CNAME does not resolve")
    return [dangling, evil]


def test_html_escapes_attacker_controlled_fields():
    page = render_html(_hosts(), ["example.com"])
    assert "<script>alert(1)" not in page and "onerror=alert(2)>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert 'href="javascript:' not in page


def test_html_has_hash_pinned_csp():
    page = render_html(_hosts(), ["example.com"])
    assert "default-src 'none'" in page and "script-src 'sha256-" in page
    assert page.count("<script>") == 1  # only the report's own script


def test_jsonl_excludes_body_samples(tmp_path):
    path = tmp_path / "hosts.jsonl"
    write_jsonl(_hosts(), path)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert rows[0]["takeover"]["service"] == "Microsoft Azure"
    assert "secret body" not in path.read_text()


def test_csv_neutralises_formula_injection(tmp_path):
    host = Host("f.example.com", dns=DnsRecord(a=["1.1.1.1"]))
    host.http = [HttpResult(url="https://f.example.com/", status=200, title="=HYPERLINK(\"http://x\")")]
    path = tmp_path / "hosts.csv"
    write_csv([host], path)
    row = next(csv.DictReader(path.open()))
    assert row["title"].startswith("'=")
