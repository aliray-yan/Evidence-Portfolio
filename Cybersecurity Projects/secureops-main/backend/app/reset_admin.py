"""Give the admin account a new one-time password: python -m app.reset_admin"""
from app.database import SessionLocal, init_db
from app.services.auth_service import ADMIN_EMAIL, get_user_by_email, issue_one_time_password


def main() -> None:
    init_db()
    with SessionLocal() as db:
        user = get_user_by_email(db, ADMIN_EMAIL)
        if not user:
            raise SystemExit(f"No {ADMIN_EMAIL} account exists. Start the server once to create it.")
        password = issue_one_time_password(db, user)
        db.commit()
    print(f"{ADMIN_EMAIL}  {password}  (one-time: you choose your own at sign-in)")


if __name__ == "__main__":
    main()
