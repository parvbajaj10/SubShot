import httpx

from subshot.sources import run_sources

from .conftest import mock_client


async def test_each_source_parser():
    client = mock_client({
        "crt.sh/": httpx.Response(200, json=[
            {"name_value": "a.example.com\n*.b.example.com", "common_name": "c.example.com"}]),
        "api.certspotter.com/v1/issuances": httpx.Response(200, json=[{"dns_names": ["d.example.com"]}]),
        "web.archive.org/cdx/search/cdx": httpx.Response(200, json=[["original"], ["https://e.example.com/x?y=1"]]),
        "api.hackertarget.com/hostsearch/": httpx.Response(200, text="f.example.com,1.2.3.4\n"),
        "otx.alienvault.com": httpx.Response(200, json={"passive_dns": [{"hostname": "g.example.com"}]}),
        "jldc.me": httpx.Response(200, json=["h.example.com"]),
    })
    results = {r.source: r for r in await run_sources(client, "example.com",
               ["crtsh", "certspotter", "wayback", "hackertarget", "alienvault", "anubis"], retries=0)}
    assert set(results["crtsh"].names) >= {"a.example.com", "*.b.example.com", "c.example.com"}
    assert results["certspotter"].names == ["d.example.com"]
    assert results["wayback"].names == ["e.example.com"]
    assert results["hackertarget"].names == ["f.example.com"]
    assert results["alienvault"].names == ["g.example.com"]
    assert results["anubis"].names == ["h.example.com"]
    assert all(r.error is None for r in results.values())


async def test_failing_sources_do_not_break_the_run():
    client = mock_client({
        "crt.sh/": httpx.Response(502, text="bad gateway"),
        "api.hackertarget.com/hostsearch/": httpx.Response(200, text="API count exceeded - Increase Quota"),
        "jldc.me": httpx.ConnectError("refused"),
        "otx.alienvault.com": httpx.Response(200, text="<html>not json</html>"),
    })
    results = await run_sources(client, "example.com", ["crtsh", "hackertarget", "anubis", "alienvault"], retries=0)
    assert all(r.names == [] and r.error for r in results)
