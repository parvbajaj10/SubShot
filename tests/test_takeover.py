from subshot.models import DnsRecord, Host, HttpResult
from subshot.takeover import check


def _host(cname, nxdomain=False, body=""):
    h = Host("x.example.com", dns=DnsRecord(cname=cname, nxdomain=nxdomain, a=[] if nxdomain else ["1.2.3.4"]))
    if body:
        h.http = [HttpResult(url="https://x.example.com/", status=404, body_sample=body)]
    return h


def test_s3_fingerprint():
    body = "<Code>NoSuchBucket</Code> The specified bucket does not exist"
    t = check(_host(["victim.s3-website-us-east-1.amazonaws.com"], body=body))
    assert t and t.service == "Amazon S3" and t.confidence == "high"


def test_azure_nxdomain():
    t = check(_host(["old-app.azurewebsites.net"], nxdomain=True))
    assert t and t.service == "Microsoft Azure" and "NXDOMAIN" in t.reason


def test_edge_case_services_are_labelled():
    t = check(_host(["victim.github.io"], body="There isn't a GitHub Pages site here."))
    assert t and t.confidence == "edge"


def test_generic_dangling_cname():
    t = check(_host(["gone.someprovider.example"], nxdomain=True))
    assert t and t.service == "unknown" and t.confidence == "potential"


def test_claimed_resource_is_not_flagged():
    assert check(_host(["victim.github.io"], body="<html>Welcome to my site</html>")) is None
    assert check(_host([])) is None


def test_suffix_match_respects_label_boundaries():
    assert check(_host(["notgithub.io.evil.example"], body="There isn't a GitHub Pages site here.")) is None
