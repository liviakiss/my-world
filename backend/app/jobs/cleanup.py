import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import EmailToken, RefreshToken, SecurityEvent

logger = logging.getLogger(__name__)

SECURITY_EVENT_RETENTION = timedelta(days=90)
EMAIL_TOKEN_RETENTION = timedelta(days=7)


@dataclass
class CleanupResult:
    security_events: int = 0
    refresh_tokens: int = 0
    email_tokens: int = 0


def cleanup(db: Session, now: datetime | None = None) -> CleanupResult:
    now = now or datetime.now(timezone.utc)
    result = CleanupResult(
        security_events=db.execute(
            delete(SecurityEvent).where(SecurityEvent.created_at < now - SECURITY_EVENT_RETENTION)
        ).rowcount,
        refresh_tokens=db.execute(
            delete(RefreshToken).where(RefreshToken.expires_at < now)
        ).rowcount,
        email_tokens=db.execute(
            delete(EmailToken).where(EmailToken.expires_at < now - EMAIL_TOKEN_RETENTION)
        ).rowcount,
    )
    db.commit()
    return result


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as db:
        logger.info("Cleanup finished: %s", cleanup(db))


if __name__ == "__main__":
    main()
