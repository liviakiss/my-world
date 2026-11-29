from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import require_admin
from app.database import get_db
from app.schemas.admin import Features, FunnelStep, ProductOverview, Retention, SecurityOverview
from app.services import admin_analytics, admin_security

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

Days = Annotated[int, Query(ge=1, le=90)]


@router.get("/analytics/overview", response_model=ProductOverview)
def overview(days: Days = 30, db: Session = Depends(get_db)) -> ProductOverview:
    return admin_analytics.product_overview(db, days)


@router.get("/analytics/funnel", response_model=list[FunnelStep])
def funnel(db: Session = Depends(get_db)) -> list[FunnelStep]:
    return admin_analytics.shelf_funnel(db)


@router.get("/analytics/retention", response_model=Retention)
def retention(
    weeks: Annotated[int, Query(ge=1, le=26)] = 8, db: Session = Depends(get_db)
) -> Retention:
    return admin_analytics.retention(db, weeks)


@router.get("/analytics/features", response_model=Features)
def features(days: Days = 30, db: Session = Depends(get_db)) -> Features:
    return admin_analytics.feature_usage(db, days)


@router.get("/security/overview", response_model=SecurityOverview)
def security(days: Days = 14, db: Session = Depends(get_db)) -> SecurityOverview:
    return admin_security.security_overview(db, days)
