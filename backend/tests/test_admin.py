import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.cli.make_admin import set_role
from app.main import app
from app.models import (
    AnalyticsEvent, EntryStatus, MediaType, SecurityEvent, SecurityEventType, User, UserRole,
)
from tests.helpers import add_catalogue_work, add_entry, current_user_id, logged_in_client

ADMIN_URLS = [
    "/admin/analytics/overview",
    "/admin/analytics/funnel",
    "/admin/analytics/retention",
    "/admin/analytics/features",
    "/admin/security/overview",
]


def admin_client(db) -> TestClient:
    client = logged_in_client("admin@example.com")
    set_role(db, "admin@example.com", UserRole.ADMIN)
    return client


def make_user(db, email: str, created_at: datetime | None = None, verified: bool = False) -> uuid.UUID:
    user = User(email=email, password_hash="x", is_email_verified=verified)
    if created_at is not None:
        user.created_at = created_at
    db.add(user)
    db.commit()
    return user.id


def add_event(db, user_id, event_type: str, at: datetime) -> None:
    db.add(AnalyticsEvent(user_id=user_id, event_type=event_type, properties={}, created_at=at))
    db.commit()


@pytest.mark.parametrize("url", ADMIN_URLS)
def test_admin_pages_need_login(url):
    assert TestClient(app).get(url).status_code == 401


@pytest.mark.parametrize("url", ADMIN_URLS)
def test_normal_users_get_404_and_the_attempt_is_logged(url, db):
    client = logged_in_client("curious@example.com")

    response = client.get(url)

    assert response.status_code == 404
    denied = db.scalars(
        select(SecurityEvent).where(
            SecurityEvent.event_type == SecurityEventType.ADMIN_ACCESS_DENIED
        )
    ).all()
    assert len(denied) == 1


def test_role_can_only_be_set_from_the_command_line(db):
    client = logged_in_client("sneaky@example.com")

    client.patch("/me/notifications", json={"role": "admin"})

    assert db.scalar(select(User.role).where(User.email == "sneaky@example.com")) == UserRole.USER
    assert set_role(db, "nobody@example.com", UserRole.ADMIN) is False


def test_overview_counts_users_and_daily_activity(db):
    client = admin_client(db)
    verified_id = make_user(db, "verified@example.com", verified=True)
    make_user(db, "unverified@example.com")
    add_event(db, verified_id, "item_added", datetime.now(timezone.utc))

    body = client.get("/admin/analytics/overview", params={"days": 7}).json()

    assert body["totals"]["users"] == 3
    assert body["totals"]["verified_users"] == 1
    assert body["totals"]["active_last_7_days"] >= 2
    assert len(body["daily"]) == 7
    assert sum(day["signups"] for day in body["daily"]) == 3


def test_funnel_shows_drop_off(db):
    client = admin_client(db)
    user_id = current_user_id(client)
    statuses = [EntryStatus.WANT, EntryStatus.WANT, EntryStatus.IN_PROGRESS, EntryStatus.FINISHED]
    for number, status in enumerate(statuses):
        add_entry(db, user_id, add_catalogue_work(db, title=f"Book {number}"), status)

    steps = client.get("/admin/analytics/funnel").json()

    assert [(s["step"], s["entries"]) for s in steps] == [("added", 4), ("started", 2), ("finished", 1)]
    assert steps[1]["share_of_added"] == 0.5
    assert steps[2]["share_of_previous"] == 0.5


def test_retention_follows_a_cohort_week_by_week(db):
    client = admin_client(db)
    now = datetime.now(timezone.utc)
    three_weeks_ago = now - timedelta(weeks=3)
    loyal = make_user(db, "loyal@example.com", created_at=three_weeks_ago)
    gone = make_user(db, "gone@example.com", created_at=three_weeks_ago)
    for user_id in (loyal, gone):
        add_event(db, user_id, "user_signed_up", three_weeks_ago)
    add_event(db, loyal, "item_added", three_weeks_ago + timedelta(weeks=1))

    cohorts = client.get("/admin/analytics/retention", params={"weeks": 8}).json()["cohorts"]

    cohort = next(c for c in cohorts if c["size"] == 2)
    assert cohort["retention"][0] == 1.0
    assert cohort["retention"][1] == 0.5
    assert len(cohort["retention"]) >= 4


def test_feature_usage_and_media_mix(db):
    client = admin_client(db)
    user_id = current_user_id(client)
    add_entry(db, user_id, add_catalogue_work(db, media_type=MediaType.ANIME), EntryStatus.WANT)
    for _ in range(3):
        add_event(db, user_id, "spin_wheel_used", datetime.now(timezone.utc))

    body = client.get("/admin/analytics/features").json()

    spins = next(f for f in body["features"] if f["event_type"] == "spin_wheel_used")
    assert spins == {"event_type": "spin_wheel_used", "events": 3, "users": 1}
    assert body["media_types"] == [{"media_type": "anime", "entries": 1}]


def test_security_overview_flags_credential_stuffing(db):
    client = admin_client(db)
    victims = [make_user(db, f"victim{i}@example.com") for i in range(4)]
    attacker = "a" * 64
    now = datetime.now(timezone.utc)
    for minute in range(12):
        db.add(
            SecurityEvent(
                user_id=victims[minute % 4],
                event_type=SecurityEventType.LOGIN_FAILED,
                ip_hash=attacker,
                created_at=now - timedelta(minutes=minute),
            )
        )
    db.commit()

    body = client.get("/admin/security/overview").json()

    assert body["totals"]["login_failed"] == 12
    assert body["daily"][-1]["failed_logins"] == 12
    [source] = body["suspicious_sources"]
    assert source == {
        "source": "a" * 12,
        "failed_logins": 12,
        "accounts_targeted": 4,
        "pattern": "credential stuffing",
    }
    assert attacker not in str(body)


def test_dashboards_contain_no_emails_or_titles(db):
    client = admin_client(db)
    add_entry(db, current_user_id(client), add_catalogue_work(db, title="Secret Title"), EntryStatus.WANT)

    combined = "".join(client.get(url).text for url in ADMIN_URLS)

    assert "@example.com" not in combined
    assert "Secret Title" not in combined


@pytest.mark.parametrize("params", [{"days": 0}, {"days": 91}])
def test_time_range_is_limited(db, params):
    client = admin_client(db)

    assert client.get("/admin/analytics/overview", params=params).status_code == 422
