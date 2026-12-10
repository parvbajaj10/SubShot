import pytest

from subshot.cli import build_parser, main


def test_requires_a_domain(capsys):
    with pytest.raises(SystemExit):
        main([])
    assert "at least one domain" in capsys.readouterr().err


def test_rejects_unknown_source(capsys):
    with pytest.raises(SystemExit):
        main(["example.com", "-s", "crtsh,nope"])
    assert "unknown source" in capsys.readouterr().err


def test_port_parsing():
    args = build_parser().parse_args(["example.com", "-p", "443,8443"])
    assert args.ports == [443, 8443]
    with pytest.raises(SystemExit):
        build_parser().parse_args(["example.com", "-p", "70000"])


def test_writes_all_reports(tmp_path, monkeypatch, capsys):
    from subshot import cli
    from subshot.models import DnsRecord, Host, HttpResult

    host = Host("www.example.com", sources={"crtsh"}, dns=DnsRecord(a=["1.2.3.4"]))
    host.http = [HttpResult(url="https://www.example.com/", status=200, title="Home")]

    async def fake_run(opts):
        assert opts.domains == ["example.com"] and opts.ports == [443]
        return [host]

    monkeypatch.setattr(cli, "run", fake_run)
    out = tmp_path / "out"
    assert main(["example.com", "-p", "443", "-o", str(out)]) == 0
    assert {p.name for p in out.iterdir()} == {"hosts.jsonl", "hosts.csv", "report.html"}
    assert "www.example.com" in capsys.readouterr().out

    assert main(["example.com", "-p", "443", "-q"]) == 0
    assert capsys.readouterr().out.strip() == "www.example.com"
