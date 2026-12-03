from tests.helpers import add_catalogue_work, logged_in_client


def add(client, db, title: str, **update) -> str:
    work = add_catalogue_work(db, title=title)
    entry_id = client.post("/entries", json={"work_id": str(work.id), "status": "want"}).json()["id"]
    if update:
        assert client.patch(f"/entries/{entry_id}", json=update).status_code == 200
    return entry_id


def titles(response) -> list[str]:
    return [entry["work"]["title"] for entry in response.json()]


def test_tags_are_normalised_and_deduplicated(db):
    client = logged_in_client("me@example.com")
    entry_id = add(client, db, "Book")

    response = client.patch(
        f"/entries/{entry_id}", json={"tags": ["  Comfort ", "comfort", "re-read", "sci fi"]}
    )

    assert response.json()["tags"] == ["comfort", "re-read", "sci fi"]


def test_bad_tags_are_rejected(db):
    client = logged_in_client("me@example.com")
    entry_id = add(client, db, "Book")

    for tags in (["<script>"], [""], ["x" * 31], [f"t{i}" for i in range(21)], None):
        assert client.patch(f"/entries/{entry_id}", json={"tags": tags}).status_code == 422


def test_filter_by_tag_and_tag_counts_are_private(db):
    me = logged_in_client("me@example.com")
    other = logged_in_client("other@example.com")
    add(me, db, "Dune", tags=["sci fi", "comfort"])
    add(me, db, "Hobbit", tags=["comfort"])
    add(other, db, "Their book", tags=["comfort"])

    assert titles(me.get("/entries", params={"tag": "sci fi"})) == ["Dune"]
    assert me.get("/tags").json() == [
        {"tag": "comfort", "entries": 2},
        {"tag": "sci fi", "entries": 1},
    ]
    assert other.get("/tags").json() == [{"tag": "comfort", "entries": 1}]


def test_title_search_treats_wildcards_literally(db):
    client = logged_in_client("me@example.com")
    add(client, db, "100% Orange Juice")
    add(client, db, "1000 Ways")

    assert titles(client.get("/entries", params={"q": "100%"})) == ["100% Orange Juice"]
    assert titles(client.get("/entries", params={"q": "orange"})) == ["100% Orange Juice"]
    assert titles(client.get("/entries", params={"q": "_"})) == []


def test_sort_by_rating_puts_unrated_last_and_min_rating_filters(db):
    client = logged_in_client("me@example.com")
    add(client, db, "Okay", rating=3)
    add(client, db, "Unrated")
    add(client, db, "Great", rating=4.5)

    assert titles(client.get("/entries", params={"sort": "rating"})) == ["Great", "Okay", "Unrated"]
    assert titles(client.get("/entries", params={"sort": "rating", "order": "asc"})) == [
        "Okay",
        "Great",
        "Unrated",
    ]
    assert titles(client.get("/entries", params={"min_rating": 4})) == ["Great"]


def test_sort_by_title_is_case_insensitive(db):
    client = logged_in_client("me@example.com")
    for title in ("banana", "Apple", "cherry"):
        add(client, db, title)

    response = client.get("/entries", params={"sort": "title", "order": "asc"})

    assert titles(response) == ["Apple", "banana", "cherry"]


def test_unknown_sort_fields_are_rejected(db):
    client = logged_in_client("me@example.com")

    assert client.get("/entries", params={"sort": "password_hash"}).status_code == 422
    assert client.get("/entries", params={"order": "sideways"}).status_code == 422
