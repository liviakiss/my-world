import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import User, UserRole


def set_role(db: Session, email: str, role: UserRole) -> bool:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        return False
    user.role = role
    db.commit()
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Give or take away admin rights.")
    parser.add_argument("email")
    parser.add_argument("--remove", action="store_true", help="make the user a normal user again")
    args = parser.parse_args()

    role = UserRole.USER if args.remove else UserRole.ADMIN
    with SessionLocal() as db:
        changed = set_role(db, args.email, role)
    print(f"{args.email} is now {role.value}." if changed else "No user with that email.")


if __name__ == "__main__":
    main()
