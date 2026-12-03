import pytest
from starlette.requests import Request

from app.config import settings
from app.security.client_ip import client_ip


def request_with(forwarded: str | None, direct: str = "10.0.0.1") -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded is not None else []
    return Request({"type": "http", "headers": headers, "client": (direct, 1234)})


def test_forwarded_header_is_ignored_without_a_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_hops", 0)

    assert client_ip(request_with("203.0.113.9")) == "10.0.0.1"


@pytest.mark.parametrize(
    ("forwarded", "expected"),
    [
        ("203.0.113.9", "203.0.113.9"),
        ("1.2.3.4, 203.0.113.9", "203.0.113.9"),
        ("not-an-ip", "10.0.0.1"),
        ("", "10.0.0.1"),
        (None, "10.0.0.1"),
        ("2001:db8::1", "2001:db8::1"),
    ],
)
def test_one_trusted_proxy_uses_the_address_it_appended(monkeypatch, forwarded, expected):
    monkeypatch.setattr(settings, "trusted_proxy_hops", 1)

    assert client_ip(request_with(forwarded)) == expected
