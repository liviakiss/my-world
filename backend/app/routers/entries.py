import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, contains_eager

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models import Entry, EntryStatus, MediaType, ShelfItem, User, Work
from app.schemas.entries import EntryCreate, EntryResponse, EntryUpdate, SpinRequest, Tag
from app.security.rate_limit import write_limiter
from app.services.analytics import track_event
from app.services.follows import ensure_follow
from app.services.shelf import apply_status_side_effects, get_own_entry, get_visible_work

router = APIRouter(prefix="/entries", tags=["shelf"])

SortField = Literal["updated", "added", "title", "rating", "finished"]
SORT_COLUMNS = {
    "updated": Entry.updated_at,
    "added": Entry.created_at,
    "title": func.lower(Work.title),
    "rating": Entry.rating,
    "finished": Entry.finished_on,
}


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _entry_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found.")


def _invalid(field: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=[{"field": field, "message": message}],
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=EntryResponse,
    dependencies=[Depends(write_limiter)],
)
def add_entry(
    payload: EntryCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Entry:
    work = get_visible_work(db, payload.work_id, user.id)
    if work is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work not found.")

    entry = Entry(user_id=user.id, work=work, status=payload.status)
    apply_status_side_effects(entry, work)
    db.add(entry)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This work is already on your shelf."
        ) from None

    if work.is_ongoing:
        ensure_follow(db, user.id, work)

    media_type = work.media_type.value
    track_event(db, user.id, "item_added", media_type=media_type, status=entry.status.value)
    if entry.status == EntryStatus.FINISHED:
        track_event(db, user.id, "item_finished", media_type=media_type)
    db.commit()
    return entry


@router.get("", response_model=list[EntryResponse])
def list_entries(
    entry_status: EntryStatus | None = Query(default=None, alias="status"),
    media_type: MediaType | None = None,
    shelf_id: uuid.UUID | None = None,
    tag: Tag | None = None,
    q: str | None = Query(default=None, min_length=1, max_length=100),
    min_rating: Decimal | None = Query(default=None, ge=Decimal("0.5"), le=Decimal("5")),
    sort: SortField = "updated",
    order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Entry]:
    query = (
        select(Entry)
        .join(Entry.work)
        .options(contains_eager(Entry.work))
        .where(Entry.user_id == user.id)
    )
    if entry_status is not None:
        query = query.where(Entry.status == entry_status)
    if media_type is not None:
        query = query.where(Work.media_type == media_type)
    if shelf_id is not None:
        query = query.join(ShelfItem, ShelfItem.entry_id == Entry.id).where(
            ShelfItem.shelf_id == shelf_id
        )
    if tag is not None:
        query = query.where(Entry.tags.contains([tag]))
    if q is not None:
        query = query.where(Work.title.ilike(f"%{escape_like(q.strip())}%", escape="\\"))
    if min_rating is not None:
        query = query.where(Entry.rating >= min_rating)

    column = SORT_COLUMNS[sort]
    direction = column.asc() if order == "asc" else column.desc()
    query = query.order_by(direction.nulls_last(), Entry.id).limit(limit).offset(offset)
    return list(db.scalars(query).all())


@router.post("/spin", response_model=EntryResponse, dependencies=[Depends(write_limiter)])
def spin_the_wheel(
    payload: SpinRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Entry:
    statuses = [EntryStatus.WANT]
    if payload.include_paused:
        statuses.append(EntryStatus.PAUSED)

    query = (
        select(Entry)
        .join(Entry.work)
        .options(contains_eager(Entry.work))
        .where(Entry.user_id == user.id, Entry.status.in_(statuses))
    )
    if payload.media_type is not None:
        query = query.where(Work.media_type == payload.media_type)

    entry = db.scalars(query.order_by(func.random()).limit(1)).first()
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nothing on your shelf matches. Add something you want to start first.",
        )

    media_type = payload.media_type.value if payload.media_type else "any"
    track_event(db, user.id, "spin_wheel_used", media_type=media_type)
    db.commit()
    return entry


@router.get("/{entry_id}", response_model=EntryResponse)
def get_entry(
    entry_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Entry:
    entry = get_own_entry(db, entry_id, user.id)
    if entry is None:
        raise _entry_not_found()
    return entry


@router.patch("/{entry_id}", response_model=EntryResponse, dependencies=[Depends(write_limiter)])
def update_entry(
    entry_id: uuid.UUID,
    payload: EntryUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Entry:
    entry = get_own_entry(db, entry_id, user.id)
    if entry is None:
        raise _entry_not_found()

    work = entry.work
    old_status, old_rating = entry.status, entry.rating
    changes = payload.model_dump(exclude_unset=True)

    for field, value in changes.items():
        setattr(entry, field, value)
    apply_status_side_effects(entry, work)

    if entry.started_on and entry.finished_on and entry.finished_on < entry.started_on:
        raise _invalid("finished_on", "finished_on cannot be before started_on")
    if work.total_units is not None and entry.progress > work.total_units:
        raise _invalid("progress", f"progress cannot be more than {work.total_units}")

    media_type = work.media_type.value
    if entry.status != old_status:
        track_event(
            db,
            user.id,
            "status_changed",
            media_type=media_type,
            from_status=old_status.value,
            to_status=entry.status.value,
        )
        if entry.status == EntryStatus.FINISHED:
            track_event(db, user.id, "item_finished", media_type=media_type)
    if entry.rating is not None and entry.rating != old_rating:
        track_event(db, user.id, "rating_set", media_type=media_type, rating=float(entry.rating))

    db.commit()
    return entry


@router.delete(
    "/{entry_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(write_limiter)]
)
def delete_entry(
    entry_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    entry = get_own_entry(db, entry_id, user.id)
    if entry is None:
        raise _entry_not_found()
    db.delete(entry)
    db.commit()
