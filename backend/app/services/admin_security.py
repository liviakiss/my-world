from datetime import datetime, timedelta, timezone

from sqlalchemy import distinct, func, select, text
from sqlalchemy.orm import Session

from app.models import SecurityEvent, SecurityEventType, User
from app.schemas.admin import DailySecurity, SecurityOverview, SuspiciousSource

SUSPICIOUS_WINDOW = timedelta(hours=24)
SUSPICIOUS_MIN_FAILURES = 10
STUFFING_MIN_ACCOUNTS = 3
SOURCE_PREFIX_LENGTH = 12

DAILY_SECURITY_SQL = text(
    """
    WITH days AS (
        SELECT generate_series(
            CURRENT_DATE - (:days - 1) * INTERVAL '1 day', CURRENT_DATE, INTERVAL '1 day'
        )::date AS day
    ),
    counts AS (
        SELECT created_at::date AS day,
               count(*) FILTER (WHERE event_type = 'login_failed') AS failed_logins,
               count(*) FILTER (WHERE event_type = 'login_success') AS successful_logins,
               count(*) FILTER (WHERE event_type = 'account_locked') AS lockouts,
               count(*) FILTER (WHERE event_type = 'refresh_token_reused') AS token_reuse,
               count(*) FILTER (WHERE event_type = 'reauth_failed') AS reauth_failures
        FROM security_events
        WHERE created_at >= CURRENT_DATE - (:days - 1) * INTERVAL '1 day'
        GROUP BY 1
    )
    SELECT days.day,
           COALESCE(counts.failed_logins, 0) AS failed_logins,
           COALESCE(counts.successful_logins, 0) AS successful_logins,
           COALESCE(counts.lockouts, 0) AS lockouts,
           COALESCE(counts.token_reuse, 0) AS token_reuse,
           COALESCE(counts.reauth_failures, 0) AS reauth_failures
    FROM days
    LEFT JOIN counts USING (day)
    ORDER BY days.day
    """
)


def _suspicious_sources(db: Session, now: datetime) -> list[SuspiciousSource]:
    failures = func.count().label("failures")
    rows = db.execute(
        select(SecurityEvent.ip_hash, failures, func.count(distinct(SecurityEvent.user_id)))
        .where(
            SecurityEvent.event_type == SecurityEventType.LOGIN_FAILED,
            SecurityEvent.created_at >= now - SUSPICIOUS_WINDOW,
            SecurityEvent.ip_hash.is_not(None),
        )
        .group_by(SecurityEvent.ip_hash)
        .having(func.count() >= SUSPICIOUS_MIN_FAILURES)
        .order_by(failures.desc())
        .limit(10)
    )
    return [
        SuspiciousSource(
            source=ip_hash[:SOURCE_PREFIX_LENGTH],
            failed_logins=count,
            accounts_targeted=accounts,
            pattern="credential stuffing" if accounts >= STUFFING_MIN_ACCOUNTS else "brute force",
        )
        for ip_hash, count, accounts in rows
    ]


def security_overview(db: Session, days: int) -> SecurityOverview:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    totals = {event_type.value: 0 for event_type in SecurityEventType}
    for event_type, count in db.execute(
        select(SecurityEvent.event_type, func.count())
        .where(SecurityEvent.created_at >= since)
        .group_by(SecurityEvent.event_type)
    ):
        totals[event_type.value] = count

    daily = [
        DailySecurity(**row._mapping) for row in db.execute(DAILY_SECURITY_SQL, {"days": days})
    ]
    return SecurityOverview(
        days=days,
        totals=totals,
        accounts_locked_now=db.scalar(
            select(func.count()).select_from(User).where(User.locked_until > now)
        ),
        daily=daily,
        suspicious_sources=_suspicious_sources(db, now),
    )
