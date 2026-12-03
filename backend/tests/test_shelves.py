from sqlalchemy import select

from app.models import AnalyticsEvent, ShelfItem
from tests.helpers import add_catalogue_work, logged_in_client


def add_entry_via_api(client, work) -> str:
    return client.post("/entries", json={"work_id": str(work.id), "status": "want"}).json()["id"]


def create_shelf(client, name: str = "Cosy autumn"):
    return client.post("/shelves", json={"name": name})


def test_create_and_list_shelves_with_counts(db):
    client = logged_in_client("me@example.com")
    entry_id = add_entry_via_api(client, add_catalogue_work(db))

    shelf = create_shelf(client).json()
    create_shelf(client, "Abandoned")
    client.put(f"/shelves/{shelf['id']}/entries/{entry_id}")

    shelves = client.get("/shelves").json()
    assert [(s["name"], s["entry_count"]) for s in shelves] == [
        ("Abandoned", 0),
        ("Cosy autumn", 1),
    ]
    assert db.scalar(select(AnalyticsEvent).where(AnalyticsEvent.event_type == "shelf_created"))


def test_shelf_names_are_unique_per_user_not_globally(db):
    me = logged_in_client("me@example.com")
    other = logged_in_client("other@example.com")

    assert create_shelf(me).status_code == 201
    assert create_shelf(me).status_code == 409
    assert create_shelf(other).status_code == 201


def test_rename_to_an_existing_name_conflicts(db):
    client = logged_in_client("me@example.com")
    first = create_shelf(client, "First").json()
    create_shelf(client, "Second")

    response = client.patch(f"/shelves/{first['id']}", json={"name": "Second"})

    assert response.status_code == 409
    assert client.patch(f"/shelves/{first['id']}", json={"name": "Renamed"}).status_code == 200


def test_invalid_names_and_extra_fields_are_rejected(db):
    client = logged_in_client("me@example.com")

    assert create_shelf(client, "   ").status_code == 422
    assert create_shelf(client, "x" * 61).status_code == 422
    assert client.post("/shelves", json={"name": "ok", "user_id": "x"}).status_code == 422


def test_putting_an_entry_twice_is_idempotent(db):
    client = logged_in_client("me@example.com")
    entry_id = add_entry_via_api(client, add_catalogue_work(db))
    shelf_id = create_shelf(client).json()["id"]

    assert client.put(f"/shelves/{shelf_id}/entries/{entry_id}").status_code == 204
    assert client.put(f"/shelves/{shelf_id}/entries/{entry_id}").status_code == 204
    assert len(db.scalars(select(ShelfItem)).all()) == 1


def test_other_users_shelves_and_entries_are_invisible(db):
    me = logged_in_client("me@example.com")
    other = logged_in_client("other@example.com")
    my_entry = add_entry_via_api(me, add_catalogue_work(db))
    my_shelf = create_shelf(me).json()["id"]
    their_shelf = create_shelf(other).json()["id"]

    assert other.put(f"/shelves/{my_shelf}/entries/{my_entry}").status_code == 404
    assert other.put(f"/shelves/{their_shelf}/entries/{my_entry}").status_code == 404
    assert other.patch(f"/shelves/{my_shelf}", json={"name": "mine now"}).status_code == 404
    assert other.delete(f"/shelves/{my_shelf}").status_code == 404
    assert [s["name"] for s in other.get("/shelves").json()] == ["Cosy autumn"]
    assert other.get("/entries", params={"shelf_id": my_shelf}).json() == []


def test_deleting_a_shelf_keeps_the_entries(db):
    client = logged_in_client("me@example.com")
    entry_id = add_entry_via_api(client, add_catalogue_work(db))
    shelf_id = create_shelf(client).json()["id"]
    client.put(f"/shelves/{shelf_id}/entries/{entry_id}")

    assert client.delete(f"/shelves/{shelf_id}").status_code == 204

    assert client.get(f"/entries/{entry_id}").status_code == 200
    assert db.scalars(select(ShelfItem)).all() == []


def test_deleting_an_entry_removes_it_from_shelves(db):
    client = logged_in_client("me@example.com")
    entry_id = add_entry_via_api(client, add_catalogue_work(db))
    shelf_id = create_shelf(client).json()["id"]
    client.put(f"/shelves/{shelf_id}/entries/{entry_id}")

    client.delete(f"/entries/{entry_id}")

    assert client.get("/shelves").json()[0]["entry_count"] == 0


def test_filter_entries_by_shelf(db):
    client = logged_in_client("me@example.com")
    on_shelf = add_entry_via_api(client, add_catalogue_work(db, title="On shelf"))
    add_entry_via_api(client, add_catalogue_work(db, title="Not on shelf"))
    shelf_id = create_shelf(client).json()["id"]
    client.put(f"/shelves/{shelf_id}/entries/{on_shelf}")

    titles = [e["work"]["title"] for e in client.get("/entries", params={"shelf_id": shelf_id}).json()]

    assert titles == ["On shelf"]
