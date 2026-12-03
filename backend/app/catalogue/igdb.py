import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import httpx2

from app.catalogue.base import CatalogueAuthError, CatalogueError, CatalogueItem
from app.catalogue.http import request_json
from app.catalogue.sanitize import (
    clean_line,
    clean_list,
    clean_text,
    positive_int,
    safe_https_url,
)
from app.models import DataSource, DatePrecision, MediaType

TOKEN_URL = "https://id.twitch.tv/oauth2/token"
GAMES_URL = "https://api.igdb.com/v4/games"
IMAGE_HOSTS = {"images.igdb.com"}
GAME_ID = re.compile(r"\d{1,10}")
IMAGE_ID = re.compile(r"[a-z0-9]{1,40}")
QUERY_SPECIAL_CHARACTERS = re.compile(r'[";\\]')
FIELDS = (
    "name,summary,first_release_date,cover.image_id,genres.name,"
    "involved_companies.company.name,involved_companies.developer"
)
SEARCH_LIMIT = 20
TOKEN_REFRESH_MARGIN = 300


def safe_search_text(query: str) -> str:
    return " ".join(QUERY_SPECIAL_CHARACTERS.sub(" ", query).split())


def _cover_url(cover: object) -> str | None:
    image_id = cover.get("image_id") if isinstance(cover, dict) else None
    if not isinstance(image_id, str) or not IMAGE_ID.fullmatch(image_id):
        return None
    url = f"https://images.igdb.com/igdb/image/upload/t_cover_big/{image_id}.jpg"
    return safe_https_url(url, IMAGE_HOSTS)


def _developers(companies: object) -> list[str]:
    if not isinstance(companies, list):
        return []
    names = [
        company["company"].get("name")
        for company in companies
        if isinstance(company, dict)
        and company.get("developer") is True
        and isinstance(company.get("company"), dict)
    ]
    return clean_list(names, max_items=5)


def _genres(genres: object) -> list[str]:
    if not isinstance(genres, list):
        return []
    return clean_list([genre.get("name") for genre in genres if isinstance(genre, dict)])


class IgdbAdapter:
    source = DataSource.IGDB

    def __init__(
        self,
        client: httpx2.Client,
        client_id: str,
        client_secret: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.client = client
        self._client_id = client_id
        self._client_secret = client_secret
        self._clock = clock
        self._token: str | None = None
        self._token_expires_at = 0.0

    def search(self, query: str, media_type: MediaType) -> list[CatalogueItem]:
        text = safe_search_text(query)
        if not text:
            return []
        games = self._query(f'search "{text}"; fields {FIELDS}; limit {SEARCH_LIMIT};')
        items = (self._parse(game, media_type) for game in games)
        return [item for item in items if item is not None]

    def fetch(self, external_id: str, media_type: MediaType) -> CatalogueItem | None:
        if not GAME_ID.fullmatch(external_id):
            return None
        games = self._query(f"fields {FIELDS}; where id = {external_id};")
        return self._parse(games[0], media_type) if games else None

    def _access_token(self) -> str:
        if self._token is not None and self._clock() < self._token_expires_at:
            return self._token

        body = request_json(
            self.client,
            "POST",
            TOKEN_URL,
            data={
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "grant_type": "client_credentials",
            },
        )
        token = (body or {}).get("access_token")
        lifetime = positive_int((body or {}).get("expires_in"), maximum=10**8)
        if not isinstance(token, str) or lifetime is None:
            raise CatalogueError("unexpected token response")

        self._token = token
        self._token_expires_at = self._clock() + lifetime - TOKEN_REFRESH_MARGIN
        return token

    def _query(self, body: str) -> list[dict[str, Any]]:
        for attempt in range(2):
            headers = {
                "Client-ID": self._client_id,
                "Authorization": f"Bearer {self._access_token()}",
                "Content-Type": "text/plain",
            }
            try:
                games = request_json(
                    self.client, "POST", GAMES_URL, content=body, headers=headers, expect=list
                )
            except CatalogueAuthError:
                self._token = None
                if attempt == 1:
                    raise
                continue
            return [game for game in games or [] if isinstance(game, dict)]
        return []

    def _parse(self, game: dict[str, Any], media_type: MediaType) -> CatalogueItem | None:
        game_id = positive_int(game.get("id"), maximum=10**10)
        title = clean_line(game.get("name"), 500)
        if game_id is None or title is None:
            return None

        timestamp = positive_int(game.get("first_release_date"), maximum=10**11)
        released = datetime.fromtimestamp(timestamp, tz=timezone.utc).date() if timestamp else None
        return CatalogueItem(
            source=self.source,
            external_id=str(game_id),
            media_type=media_type,
            title=title,
            description=clean_text(game.get("summary"), 5000),
            creators=_developers(game.get("involved_companies")),
            genres=_genres(game.get("genres")),
            cover_url=_cover_url(game.get("cover")),
            release_date=released,
            release_date_precision=DatePrecision.DAY if released else DatePrecision.UNKNOWN,
        )
