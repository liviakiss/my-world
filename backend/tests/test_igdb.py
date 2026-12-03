import httpx2
import pytest

from app.catalogue.base import CatalogueError
from app.catalogue.igdb import IgdbAdapter, safe_search_text
from app.models import DatePrecision, MediaType

GAME = {
    "id": 1942,
    "name": "The Witcher 3: <b>Wild Hunt</b>",
    "summary": "Geralt hunts monsters.",
    "first_release_date": 1431993600,
    "cover": {"image_id": "co1wyy"},
    "genres": [{"name": "Role-playing (RPG)"}, {"name": "Adventure"}],
    "involved_companies": [
        {"company": {"name": "CD Projekt RED"}, "developer": True},
        {"company": {"name": "Bandai Namco"}, "developer": False},
    ],
}


class FakeIgdb:
    def __init__(self, games=None, reject_first_token: bool = False) -> None:
        self.games = [GAME] if games is None else games
        self.requests: list[httpx2.Request] = []
        self.tokens_issued = 0
        self.reject_first_token = reject_first_token

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.host == "id.twitch.tv":
            self.tokens_issued += 1
            return httpx2.Response(
                200, json={"access_token": f"token-{self.tokens_issued}", "expires_in": 5000}
            )
        if self.reject_first_token and request.headers["Authorization"] == "Bearer token-1":
            return httpx2.Response(401)
        return httpx2.Response(200, json=self.games)

    def adapter(self, clock=lambda: 0.0) -> IgdbAdapter:
        client = httpx2.Client(transport=httpx2.MockTransport(self.handler))
        return IgdbAdapter(client, "client-id", "client-secret", clock=clock)

    def game_requests(self) -> list[httpx2.Request]:
        return [r for r in self.requests if r.url.host == "api.igdb.com"]


def test_search_parses_and_cleans_games():
    fake = FakeIgdb()

    [item] = fake.adapter().search("witcher", MediaType.GAME)

    assert item.external_id == "1942"
    assert item.title == "The Witcher 3: Wild Hunt"
    assert item.creators == ["CD Projekt RED"]
    assert item.genres == ["Role-playing (RPG)", "Adventure"]
    assert item.cover_url == "https://images.igdb.com/igdb/image/upload/t_cover_big/co1wyy.jpg"
    assert item.release_date.isoformat() == "2015-05-19"
    assert item.release_date_precision == DatePrecision.DAY


def test_secret_goes_only_to_twitch_and_token_is_reused():
    fake = FakeIgdb()
    adapter = fake.adapter()

    adapter.search("witcher", MediaType.GAME)
    adapter.search("zelda", MediaType.GAME)

    assert fake.tokens_issued == 1
    for request in fake.game_requests():
        assert request.headers["Client-ID"] == "client-id"
        assert request.headers["Authorization"] == "Bearer token-1"
        assert b"client-secret" not in request.content
        assert "client-secret" not in str(request.url)


def test_expired_token_is_refreshed():
    fake = FakeIgdb()
    now = [0.0]
    adapter = fake.adapter(clock=lambda: now[0])

    adapter.search("witcher", MediaType.GAME)
    now[0] = 4800.0
    adapter.search("witcher", MediaType.GAME)

    assert fake.tokens_issued == 2


def test_rejected_token_is_retried_once_with_a_new_one():
    fake = FakeIgdb(reject_first_token=True)

    items = fake.adapter().search("witcher", MediaType.GAME)

    assert len(items) == 1
    assert fake.tokens_issued == 2


def test_query_injection_characters_are_removed():
    fake = FakeIgdb()

    fake.adapter().search('zelda"; fields *; where id = 1; \\', MediaType.GAME)

    body = fake.game_requests()[0].content.decode()
    assert body.startswith('search "zelda fields * where id = 1"; fields ')
    assert safe_search_text('";\\') == ""


def test_fetch_validates_the_id_before_any_request():
    fake = FakeIgdb()

    assert fake.adapter().fetch("1; fields *", MediaType.GAME) is None
    assert fake.requests == []


def test_bad_covers_and_malformed_games_are_dropped():
    games = [
        {**GAME, "cover": {"image_id": "../../evil"}},
        {"id": "not-a-number", "name": "Broken"},
        {"id": 7},
        "not a dict",
    ]
    fake = FakeIgdb(games=games)

    items = fake.adapter().search("witcher", MediaType.GAME)

    assert len(items) == 1
    assert items[0].cover_url is None


def test_upstream_failure_becomes_catalogue_error():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500)

    adapter = IgdbAdapter(httpx2.Client(transport=httpx2.MockTransport(handler)), "id", "secret")

    with pytest.raises(CatalogueError):
        adapter.search("witcher", MediaType.GAME)
