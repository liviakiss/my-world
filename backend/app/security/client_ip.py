from ipaddress import ip_address

from fastapi import Request

from app.config import settings


def _valid_ip(value: str) -> str | None:
    try:
        return str(ip_address(value.strip()))
    except ValueError:
        return None


def client_ip(request: Request) -> str | None:
    direct = request.client.host if request.client else None
    hops = settings.trusted_proxy_hops
    if hops == 0:
        return direct

    forwarded = request.headers.get("x-forwarded-for", "")
    addresses = [part for part in forwarded.split(",") if part.strip()]
    if len(addresses) < hops:
        return direct
    return _valid_ip(addresses[-hops]) or direct
