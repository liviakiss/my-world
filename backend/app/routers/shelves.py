import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models import Shelf, ShelfItem, User
from app.schemas.shelves import ShelfCreate, ShelfResponse, TagCount
from app.security.rate_limit import write_limiter
from app.services.analytics import track_event
from app.services.shelf import get_own_entry

router = APIRouter(tags=["shelves"])

MAX_SHELVES_PER_USER = 50

TAG_COUNTS_SQL = text(
    """
    SELECT tag, count(*) AS entry_count
    FROM entries, jsonb_array_elements_text(entries.tags) AS tag
    WHERE entries.user_id = :user_id
    GROUP BY tag
    ORDER BY entry_count DESC, tag
    """
)


def _own_shelf(db: Session, shelf_id: uuid.UUID, user_id: uuid.UUID) -> Shelf:
    shelf = db.scalar(select(Shelf).where(Shelf.id == shelf_id, Shelf.user_id == user_id))
    if shelf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shelf not found.")
    return shelf


def _entry_count(db: Session, shelf_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count()).select_from(ShelfItem).where(ShelfItem.shelf_id == shelf_id)
    )


def _response(shelf: Shelf, entry_count: int) -> ShelfResponse:
    return ShelfResponse(
        id=shelf.id, name=shelf.name, entry_count=entry_count, created_at=shelf.created_at
    )


def _name_taken() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail="You already have a shelf with this name."
    )


@router.get("/shelves", response_model=list[ShelfResponse])
def list_shelves(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ShelfResponse]:
    rows = db.execute(
        select(Shelf, func.count(ShelfItem.entry_id))
        .outerjoin(ShelfItem, ShelfItem.shelf_id == Shelf.id)
        .where(Shelf.user_id == user.id)
        .group_by(Shelf.id)
        .order_by(func.lower(Shelf.name))
    )
    return [_response(shelf, count) for shelf, count in rows]


@router.post(
    "/shelves",
    status_code=status.HTTP_201_CREATED,
    response_model=ShelfResponse,
    dependencies=[Depends(write_limiter)],
)
def create_shelf(
    payload: ShelfCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShelfResponse:
    owned = db.scalar(select(func.count()).select_from(Shelf).where(Shelf.user_id == user.id))
    if owned >= MAX_SHELVES_PER_USER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Shelf limit reached.")

    shelf = Shelf(user_id=user.id, name=payload.name)
    db.add(shelf)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _name_taken() from None
    track_event(db, user.id, "shelf_created")
    db.commit()
    return _response(shelf, 0)


@router.patch(
    "/shelves/{shelf_id}", response_model=ShelfResponse, dependencies=[Depends(write_limiter)]
)
def rename_shelf(
    shelf_id: uuid.UUID,
    payload: ShelfCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShelfResponse:
    shelf = _own_shelf(db, shelf_id, user.id)
    shelf.name = payload.name
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _name_taken() from None
    return _response(shelf, _entry_count(db, shelf.id))


@router.delete(
    "/shelves/{shelf_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(write_limiter)],
)
def delete_shelf(
    shelf_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    db.delete(_own_shelf(db, shelf_id, user.id))
    db.commit()


@router.put(
    "/shelves/{shelf_id}/entries/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(write_limiter)],
)
def put_on_shelf(
    shelf_id: uuid.UUID,
    entry_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    shelf = _own_shelf(db, shelf_id, user.id)
    if get_own_entry(db, entry_id, user.id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found.")

    if db.get(ShelfItem, (shelf.id, entry_id)) is None:
        db.add(ShelfItem(shelf_id=shelf.id, entry_id=entry_id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/shelves/{shelf_id}/entries/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(write_limiter)],
)
def take_off_shelf(
    shelf_id: uuid.UUID,
    entry_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    shelf = _own_shelf(db, shelf_id, user.id)
    item = db.get(ShelfItem, (shelf.id, entry_id))
    if item is not None:
        db.delete(item)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tags", response_model=list[TagCount])
def my_tags(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TagCount]:
    rows = db.execute(TAG_COUNTS_SQL, {"user_id": user.id})
    return [TagCount(tag=row.tag, entries=row.entry_count) for row in rows]
