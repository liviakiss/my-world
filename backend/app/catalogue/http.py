from typing import Any

import httpx2

from app.catalogue.base import CatalogueAuthError, CatalogueError

MAX_RESPONSE_BYTES = 2_000_000
REQUEST_TIMEOUT = httpx2.Timeout(5.0)


def create_client(user_agent: str) -> httpx2.Client:
    return httpx2.Client(
        timeout=REQUEST_TIMEOUT,
        follow_redirects=False,
        headers={"User-Agent": user_agent, "Accept": "application/json"},
    )


def request_json(
    client: httpx2.Client,
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    content: str | None = None,
    data: dict[str, str] | None = None,
    expect: type = dict,
) -> Any:
    try:
        response = client.request(
            method, url, params=params, headers=headers, content=content, data=data
        )
    except httpx2.HTTPError as exc:
        raise CatalogueError(f"request failed: {type(exc).__name__}") from exc

    if response.status_code == 404:
        return None
    if response.status_code == 401:
        raise CatalogueAuthError("credentials rejected")
    if response.status_code != 200:
        raise CatalogueError(f"unexpected status {response.status_code}")
    if len(response.content) > MAX_RESPONSE_BYTES:
        raise CatalogueError("response too large")

    try:
        body = response.json()
    except ValueError as exc:
        raise CatalogueError("invalid JSON") from exc
    if not isinstance(body, expect):
        raise CatalogueError("unexpected JSON shape")
    return body


def get_json(
    client: httpx2.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    return request_json(client, "GET", url, params=params, headers=headers)
