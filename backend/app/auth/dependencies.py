from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.cookies import ACCESS_COOKIE
from app.auth.tokens import decode_access_token
from app.database import get_db
from app.models import SecurityEventType, User, UserRole
from app.services.security_log import log_security_event


def get_current_user(
    db: Session = Depends(get_db),
    access_token: str | None = Cookie(default=None, alias=ACCESS_COOKIE),
) -> User:
    user_id = decode_access_token(access_token) if access_token else None
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return user


def require_admin(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if user.role == UserRole.ADMIN:
        return user
    log_security_event(db, request, SecurityEventType.ADMIN_ACCESS_DENIED, user.id)
    db.commit()
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
