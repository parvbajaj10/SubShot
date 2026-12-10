import httpx

from subshot.models import Host
from subshot.probe import extract_title, fetch, probe_hosts, urls_for

from .conftest import mock_client


def test_extract_title():
    assert extract_title(b"<html><head><TITLE>\n  Admin &amp; Login </TITLE>") == "Admin & Login"
    assert extract_title(b"<html>no title</html>") == ""


def test_urls_for_ports():
    assert urls_for("a.example.com", [443, 80, 8443, 8080]) == [
        "https://a.example.com/", "http://a.example.com/",
        "https://a.example.com:8443/", "http://a.example.com:8080/"]


async def test_fetch_collects_metadata_and_redirects():
    client = mock_client({
        "app.example.com/": httpx.Response(302, headers={"location": "https://app.example.com/login"}),
        "app.example.com/login": httpx.Response(
            200, text='<title>Sign in</title><script src="/_next/static/x.js"></script>',
            headers={"server": "nginx", "cf-ray": "abc", "set-cookie": "PHPSESSID=1"}),
    })
    r = await fetch(client, "https://app.example.com/")
    assert r.status == 200 and r.title == "Sign in" and r.server == "nginx"
    assert r.final_url == "https://app.example.com/login"
    assert r.redirects == ["https://app.example.com/login"]
    assert r.tech == ["Cloudflare", "Next.js", "PHP"]
    assert r.body_hash and r.error is None


async def test_fetch_records_errors():
    client = mock_client({"down.example.com": httpx.ConnectTimeout("timeout")})
    r = await fetch(client, "https://down.example.com/")
    assert r.status is None and r.error == "ConnectTimeout"


async def test_probe_hosts_tries_every_port():
    client = mock_client({"a.example.com": httpx.Response(200, text="<title>A</title>")})
    host = Host("a.example.com")
    await probe_hosts(client, [host], [443, 80])
    assert [r.url for r in host.http] == ["http://a.example.com/", "https://a.example.com/"]
