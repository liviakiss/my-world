from sqlalchemy import func, select

from app.cli.seed_demo import DEMO_DOMAIN, clear, seed
from app.models import AnalyticsEvent, SecurityEvent, User, Work
from tests.helpers import logged_in_client


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_demo_data_is_created_and_removed_without_touching_real_users(db):
    logged_in_client("real@example.com")

    seed(db, users=15)

    assert count(db, User) == 16
    assert count(db, AnalyticsEvent) > 15
    assert count(db, SecurityEvent) >= 40

    clear(db)

    assert db.scalars(select(User.email)).all() == ["real@example.com"]
    assert db.scalar(select(func.count()).where(User.email.like(f"%{DEMO_DOMAIN}"))) == 0
    assert count(db, Work) == 0
