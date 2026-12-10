import pytest

from subshot.names import Scope, normalise, normalise_all


@pytest.mark.parametrize("raw,expected", [
    ("API.Example.com", "api.example.com"),
    ("*.dev.example.com", "dev.example.com"),
    ("www.example.com.", "www.example.com"),
    ("https://shop.example.com:8443/path", "shop.example.com"),
    ("admin@mail.example.com", "mail.example.com"),
    ("example.com", "example.com"),
    ("example.com.evil.net", None),
    ("notexample.com", None),
    ("bad_label-.example.com", None),
    ("in valid.example.com", None),
    ("", None),
])
def test_normalise(raw, expected):
    assert normalise(raw, "example.com") == expected


def test_normalise_all_splits_multi_name_fields():
    # crt.sh packs several SANs into one newline-separated field
    assert normalise_all(["a.example.com\n*.b.example.com", "c.other.com"], "example.com") == {
        "a.example.com", "b.example.com"}


def test_scope_rules():
    scope = Scope(["*.example.com", "example.com", "!legacy.example.com", "!*.corp.example.com", "# comment"])
    assert scope.allows("api.example.com")
    assert scope.allows("example.com")
    assert not scope.allows("legacy.example.com")
    assert not scope.allows("vpn.corp.example.com")
    assert not scope.allows("example.org")


def test_empty_scope_allows_everything_not_excluded():
    scope = Scope(["!secret.example.com"])
    assert scope.allows("www.example.com") and not scope.allows("secret.example.com")
