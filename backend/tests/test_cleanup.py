import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.jobs.cleanup import cleanup
from app.models import EmailToken, RefreshToken, SecurityEvent, SecurityEventType, TokenPurpose
from tests.helpers import current_user_id, logged_in_client


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_cleanup_removes_only_old_records(db):
    user_id = current_user_id(logged_in_client("me@example.com"))
    now = datetime.now(timezone.utc)
    db.query(SecurityEvent).delete()
    db.query(RefreshToken).delete()
    db.add_all(
        [
            SecurityEvent(event_type=SecurityEventType.LOGIN_FAILED, created_at=now - timedelta(days=91)),
            SecurityEvent(event_type=SecurityEventType.LOGIN_FAILED, created_at=now - timedelta(days=89)),
            RefreshToken(
                user_id=user_id, family_id=uuid.uuid4(), token_hash="a" * 64,
                expires_at=now - timedelta(minutes=1),
            ),
            RefreshToken(
                user_id=user_id, family_id=uuid.uuid4(), token_hash="b" * 64,
                expires_at=now + timedelta(days=1),
            ),
            EmailToken(
                user_id=user_id, purpose=TokenPurpose.VERIFY_EMAIL, token_hash="c" * 64,
                expires_at=now - timedelta(days=8),
            ),
            EmailToken(
                user_id=user_id, purpose=TokenPurpose.VERIFY_EMAIL, token_hash="d" * 64,
                expires_at=now - timedelta(days=1),
            ),
        ]
    )
    db.commit()
    email_tokens_before = count(db, EmailToken)

    result = cleanup(db, now=now)

    assert (result.security_events, result.refresh_tokens, result.email_tokens) == (1, 1, 1)
    assert count(db, SecurityEvent) == 1
    assert count(db, RefreshToken) == 1
    assert count(db, EmailToken) == email_tokens_before - 1
