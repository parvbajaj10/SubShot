import httpx

from subshot.core import Options, run
from subshot.models import DnsRecord
from subshot.names import Scope

from .conftest import FakeResolver, mock_client


def _passive():
    return mock_client({
        "crt.sh/": httpx.Response(200, json=[{
            "name_value": "www.example.com\napi.example.com\nold.example.com\nlegacy.example.com"}]),
    })


def _records():
    return {
        "example.com": DnsRecord(a=["93.184.215.14"]),
        "www.example.com": DnsRecord(a=["93.184.215.14"]),
        "api.example.com": DnsRecord(a=["10.0.0.5"]),
        "old.example.com": DnsRecord(cname=["old-app.azurewebsites.net"], nxdomain=True),
        "legacy.example.com": DnsRecord(a=["10.0.0.9"]),
    }


async def test_end_to_end_with_scope_and_takeover():
    probe = mock_client({
        "www.example.com": httpx.Response(200, text="<title>Home</title>"),
        "api.example.com": httpx.Response(401, text='{"error":"unauthorized"}'),
        "example.com": httpx.Response(301, headers={"location": "https://www.example.com/"}),
    })
    scope = Scope(["*.example.com", "example.com", "!legacy.example.com"])
    opts = Options(domains=["example.com"], sources=["crtsh"], scope=scope)
    hosts = await run(opts, passive_client=_passive(), probe_client=probe, resolver=FakeResolver(_records()),
                      progress=lambda _m: None)
    by_name = {h.name: h for h in hosts}

    assert set(by_name) == {"example.com", "www.example.com", "api.example.com", "old.example.com"}
    assert hosts[0].name == "old.example.com" and hosts[0].takeover.service == "Microsoft Azure"
    assert by_name["api.example.com"].live[0].status == 401
    assert by_name["www.example.com"].sources == {"crtsh"}
    assert by_name["example.com"].sources == {"input"}


async def test_bruteforce_discards_wildcard_hits(tmp_path):
    wordlist = tmp_path / "words.txt"
    wordlist.write_text("dev\nstaging\n# comment\nrandomjunk\n")
    records = {"example.com": DnsRecord(a=["1.1.1.1"]), "dev.example.com": DnsRecord(a=["10.1.1.1"])}
    resolver = FakeResolver(records, wildcard=DnsRecord(a=["9.9.9.9"]))
    opts = Options(domains=["example.com"], sources=[], wordlist=wordlist, probe=False)
    hosts = await run(opts, passive_client=_passive(), probe_client=mock_client({}), resolver=resolver,
                      progress=lambda _m: None)
    assert {h.name for h in hosts} == {"example.com", "dev.example.com"}
    assert next(h for h in hosts if h.name == "dev.example.com").sources == {"bruteforce"}
