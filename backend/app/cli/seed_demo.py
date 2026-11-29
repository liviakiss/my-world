import argparse
import hashlib
import random
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import (
    AnalyticsEvent, DataSource, Entry, EntryStatus, MediaType, SecurityEvent,
    SecurityEventType, User, Work,
)

DEMO_DOMAIN = "@example.test"
DEMO_SOURCE_PREFIX = "demo:"
DEMO_USER_AGENT = "my-world-demo-seed"
STATUS_WEIGHTS = {
    EntryStatus.WANT: 40,
    EntryStatus.IN_PROGRESS: 20,
    EntryStatus.FINISHED: 30,
    EntryStatus.PAUSED: 5,
    EntryStatus.DROPPED: 5,
}


def _fake_ip_hash(rng: random.Random) -> str:
    return hashlib.sha256(f"demo-{rng.random()}".encode()).hexdigest()


def _demo_works(db: Session, rng: random.Random) -> list[Work]:
    works = []
    for number in range(60):
        media_type = rng.choice(list(MediaType))
        works.append(
            Work(
                title=f"Demo {media_type.value.title()} {number + 1}",
                media_type=media_type,
                source=DataSource.OPEN_LIBRARY,
                external_id=f"{DEMO_SOURCE_PREFIX}{uuid.uuid4().hex}",
                total_units=rng.randint(1, 600),
            )
        )
    db.add_all(works)
    db.flush()
    return works


def _event(user_id, event_type: str, at: datetime, **properties) -> AnalyticsEvent:
    return AnalyticsEvent(user_id=user_id, event_type=event_type, properties=properties, created_at=at)


def _demo_user(db: Session, rng: random.Random, number: int, works: list[Work], now: datetime) -> None:
    signed_up = now - timedelta(days=rng.randint(0, 70), hours=rng.randint(0, 23))
    user = User(
        email=f"demo{number}{DEMO_DOMAIN}",
        password_hash=None,
        is_email_verified=rng.random() < 0.8,
        created_at=signed_up,
    )
    db.add(user)
    db.flush()
    db.add(_event(user.id, "user_signed_up", signed_up))

    staying_power = rng.random()
    for work in rng.sample(works, rng.randint(1, 12)):
        added = signed_up + timedelta(days=rng.expovariate(1 / (14 * staying_power + 1)))
        if added > now:
            continue
        status = rng.choices(list(STATUS_WEIGHTS), weights=list(STATUS_WEIGHTS.values()))[0]
        started = None
        if status != EntryStatus.WANT:
            started = min(added.date() + timedelta(days=rng.randint(0, 10)), now.date())
        finished = None
        if status == EntryStatus.FINISHED and started:
            finished = min(started + timedelta(days=rng.randint(1, 45)), now.date())
        db.add(
            Entry(
                user_id=user.id,
                work_id=work.id,
                status=status,
                started_on=started,
                finished_on=finished,
                created_at=added,
            )
        )
        media = work.media_type.value
        db.add(_event(user.id, "item_added", added, media_type=media, status=status.value))
        if rng.random() < 0.2:
            db.add(_event(user.id, "spin_wheel_used", added, media_type="any"))
        if finished:
            at = datetime.combine(finished, added.timetz())
            db.add(_event(user.id, "item_finished", at, media_type=media))

    for day in range((now - signed_up).days):
        if rng.random() < 0.05:
            at = signed_up + timedelta(days=day, hours=rng.randint(0, 23))
            db.add(
                SecurityEvent(
                    user_id=user.id,
                    event_type=SecurityEventType.LOGIN_SUCCESS,
                    ip_hash=_fake_ip_hash(rng),
                    user_agent=DEMO_USER_AGENT,
                    created_at=at,
                )
            )


def _demo_attack(db: Session, rng: random.Random, now: datetime) -> None:
    attacker = _fake_ip_hash(rng)
    victims = db.scalars(select(User.id).where(User.email.like(f"%{DEMO_DOMAIN}")).limit(8)).all()
    for minute in range(40):
        db.add(
            SecurityEvent(
                user_id=rng.choice(victims) if victims else None,
                event_type=SecurityEventType.LOGIN_FAILED,
                ip_hash=attacker,
                user_agent=DEMO_USER_AGENT,
                created_at=now - timedelta(hours=3, minutes=minute),
            )
        )


def seed(db: Session, users: int, seed_value: int = 42) -> None:
    rng = random.Random(seed_value)
    now = datetime.now(timezone.utc)
    works = _demo_works(db, rng)
    for number in range(users):
        _demo_user(db, rng, number, works, now)
    db.flush()
    _demo_attack(db, rng, now)
    db.commit()


def clear(db: Session) -> None:
    db.execute(delete(SecurityEvent).where(SecurityEvent.user_agent == DEMO_USER_AGENT))
    db.execute(delete(User).where(User.email.like(f"%{DEMO_DOMAIN}")))
    db.execute(delete(Work).where(Work.external_id.like(f"{DEMO_SOURCE_PREFIX}%")))
    db.commit()


def main() -> None:
    if settings.is_production:
        raise SystemExit("Refusing to create demo data in production.")
    parser = argparse.ArgumentParser(description="Create or remove fake data for the dashboards.")
    parser.add_argument("--users", type=int, default=60)
    parser.add_argument("--clear", action="store_true", help="remove all demo data")
    args = parser.parse_args()

    with SessionLocal() as db:
        clear(db)
        if args.clear:
            print("Demo data removed.")
            return
        seed(db, args.users)
    print(f"Created demo data for {args.users} users.")


if __name__ == "__main__":
    main()
