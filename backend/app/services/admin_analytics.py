from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import distinct, func, or_, select, text
from sqlalchemy.orm import Session

from app.models import AnalyticsEvent, Entry, EntryStatus, Follow, User, Work
from app.schemas.admin import (
    Cohort,
    DailyActivity,
    FeatureUsage,
    Features,
    FunnelStep,
    MediaTypeShare,
    ProductOverview,
    ProductTotals,
    Retention,
)

DAILY_ACTIVITY_SQL = text(
    """
    WITH days AS (
        SELECT generate_series(
            CURRENT_DATE - (:days - 1) * INTERVAL '1 day', CURRENT_DATE, INTERVAL '1 day'
        )::date AS day
    ),
    signups AS (
        SELECT created_at::date AS day, count(*) AS total
        FROM users
        WHERE created_at >= CURRENT_DATE - (:days - 1) * INTERVAL '1 day'
        GROUP BY 1
    ),
    active AS (
        SELECT created_at::date AS day, count(DISTINCT user_id) AS total
        FROM events
        WHERE created_at >= CURRENT_DATE - (:days - 1) * INTERVAL '1 day'
        GROUP BY 1
    )
    SELECT days.day, COALESCE(signups.total, 0) AS signups, COALESCE(active.total, 0) AS active_users
    FROM days
    LEFT JOIN signups USING (day)
    LEFT JOIN active USING (day)
    ORDER BY days.day
    """
)

COHORT_SIZES_SQL = text(
    """
    SELECT date_trunc('week', created_at)::date AS cohort_week, count(*) AS size
    FROM users
    WHERE created_at >= date_trunc('week', now()) - (:weeks - 1) * INTERVAL '1 week'
    GROUP BY 1
    ORDER BY 1
    """
)

COHORT_ACTIVITY_SQL = text(
    """
    WITH cohorts AS (
        SELECT id AS user_id, date_trunc('week', created_at)::date AS cohort_week
        FROM users
        WHERE created_at >= date_trunc('week', now()) - (:weeks - 1) * INTERVAL '1 week'
    ),
    activity AS (
        SELECT DISTINCT events.user_id, date_trunc('week', events.created_at)::date AS active_week
        FROM events
        JOIN cohorts ON cohorts.user_id = events.user_id
    )
    SELECT cohorts.cohort_week,
           (activity.active_week - cohorts.cohort_week) / 7 AS week_number,
           count(DISTINCT activity.user_id) AS active
    FROM cohorts
    JOIN activity ON activity.user_id = cohorts.user_id
    WHERE activity.active_week >= cohorts.cohort_week
    GROUP BY 1, 2
    """
)


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _active_users_since(db: Session, since: datetime) -> int:
    return db.scalar(
        select(func.count(distinct(AnalyticsEvent.user_id))).where(AnalyticsEvent.created_at >= since)
    )


def product_overview(db: Session, days: int) -> ProductOverview:
    now = datetime.now(timezone.utc)
    users, verified = db.execute(
        select(func.count(), func.count().filter(User.is_email_verified.is_(True)))
    ).one()
    totals = ProductTotals(
        users=users,
        verified_users=verified,
        verified_rate=_share(verified, users),
        active_last_7_days=_active_users_since(db, now - timedelta(days=7)),
        active_last_30_days=_active_users_since(db, now - timedelta(days=30)),
        entries=db.scalar(select(func.count()).select_from(Entry)),
        follows=db.scalar(select(func.count()).select_from(Follow)),
    )
    rows = db.execute(DAILY_ACTIVITY_SQL, {"days": days})
    daily = [DailyActivity(day=r.day, signups=r.signups, active_users=r.active_users) for r in rows]
    return ProductOverview(days=days, totals=totals, daily=daily)


def shelf_funnel(db: Session) -> list[FunnelStep]:
    started = or_(Entry.started_on.is_not(None), Entry.status != EntryStatus.WANT)
    added, started_count, finished = db.execute(
        select(
            func.count(),
            func.count().filter(started),
            func.count().filter(Entry.status == EntryStatus.FINISHED),
        )
    ).one()

    steps = [("added", added), ("started", started_count), ("finished", finished)]
    result = []
    previous = None
    for name, count in steps:
        result.append(
            FunnelStep(
                step=name,
                entries=count,
                share_of_added=_share(count, added),
                share_of_previous=_share(count, previous) if previous is not None else None,
            )
        )
        previous = count
    return result


def retention(db: Session, weeks: int) -> Retention:
    sizes = {row.cohort_week: row.size for row in db.execute(COHORT_SIZES_SQL, {"weeks": weeks})}
    active: dict = defaultdict(dict)
    for row in db.execute(COHORT_ACTIVITY_SQL, {"weeks": weeks}):
        active[row.cohort_week][row.week_number] = row.active

    this_week = datetime.now(timezone.utc).date()
    cohorts = []
    for cohort_week, size in sizes.items():
        weeks_observed = (this_week - cohort_week).days // 7 + 1
        cohorts.append(
            Cohort(
                cohort_week=cohort_week,
                size=size,
                retention=[
                    round(active[cohort_week].get(week, 0) / size, 3)
                    for week in range(weeks_observed)
                ],
            )
        )
    return Retention(weeks=weeks, cohorts=cohorts)


def feature_usage(db: Session, days: int) -> Features:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    events = func.count().label("events")
    feature_rows = db.execute(
        select(AnalyticsEvent.event_type, events, func.count(distinct(AnalyticsEvent.user_id)))
        .where(AnalyticsEvent.created_at >= since)
        .group_by(AnalyticsEvent.event_type)
        .order_by(events.desc(), AnalyticsEvent.event_type)
    )
    entries = func.count().label("entries")
    media_rows = db.execute(
        select(Work.media_type, entries)
        .join(Entry.work)
        .group_by(Work.media_type)
        .order_by(entries.desc(), Work.media_type)
    )
    return Features(
        days=days,
        features=[FeatureUsage(event_type=t, events=e, users=u) for t, e, u in feature_rows],
        media_types=[MediaTypeShare(media_type=m, entries=n) for m, n in media_rows],
    )
