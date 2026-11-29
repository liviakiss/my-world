from datetime import date

from pydantic import BaseModel

from app.models import MediaType


class ProductTotals(BaseModel):
    users: int
    verified_users: int
    verified_rate: float | None
    active_last_7_days: int
    active_last_30_days: int
    entries: int
    follows: int


class DailyActivity(BaseModel):
    day: date
    signups: int
    active_users: int


class ProductOverview(BaseModel):
    days: int
    totals: ProductTotals
    daily: list[DailyActivity]


class FunnelStep(BaseModel):
    step: str
    entries: int
    share_of_added: float | None
    share_of_previous: float | None


class Cohort(BaseModel):
    cohort_week: date
    size: int
    retention: list[float]


class Retention(BaseModel):
    weeks: int
    cohorts: list[Cohort]


class FeatureUsage(BaseModel):
    event_type: str
    events: int
    users: int


class MediaTypeShare(BaseModel):
    media_type: MediaType
    entries: int


class Features(BaseModel):
    days: int
    features: list[FeatureUsage]
    media_types: list[MediaTypeShare]


class DailySecurity(BaseModel):
    day: date
    failed_logins: int
    successful_logins: int
    lockouts: int
    token_reuse: int
    reauth_failures: int


class SuspiciousSource(BaseModel):
    source: str
    failed_logins: int
    accounts_targeted: int
    pattern: str


class SecurityOverview(BaseModel):
    days: int
    totals: dict[str, int]
    accounts_locked_now: int
    daily: list[DailySecurity]
    suspicious_sources: list[SuspiciousSource]
