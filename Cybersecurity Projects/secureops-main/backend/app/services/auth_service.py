import secrets
from datetime import timedelta

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.user import AuditLog, User, UserRole, UserSession
from app.schemas.user import UserCreate
from app.utils.helpers import now_utc
from app.utils.security import create_access_token, create_refresh_token, hash_password, verify_password


ADMIN_EMAIL = "admin@secureops.local"
DEMO_ACCOUNTS = [
    ("senior@secureops.local", "Maya Senior Analyst", UserRole.SENIOR_ANALYST),
    ("analyst1@secureops.local", "Aiden Malware Analyst", UserRole.ANALYST),
    ("analyst2@secureops.local", "Noor Incident Analyst", UserRole.ANALYST),
    ("viewer@secureops.local", "Executive Viewer", UserRole.VIEWER),
]
# Older versions gave every account this password. It is kept only to find and replace it.
PUBLISHED_PASSWORD = "SecureOps!2026"


def log_audit(db: Session, user_id: str | None, action: str, request: Request | None = None, details: dict | None = None) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            ip_address=request.client.host if request and request.client else None,
            details=details or {},
        )
    )


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.execute(select(User).where(User.email == email.lower())).scalar_one_or_none()


def create_user(db: Session, payload: UserCreate) -> User:
    if get_user_by_email(db, payload.email):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)
    db.flush()
    return user


def authenticate(db: Session, email: str, password: str, request: Request | None = None) -> User:
    user = get_user_by_email(db, email)
    if not user or not verify_password(password, user.password_hash) or not user.is_active:
        log_audit(db, user.id if user else None, "failed_login", request, {"email": email})
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    user.last_login = now_utc()
    log_audit(db, user.id, "login", request)
    return user


def issue_tokens(db: Session, user: User, request: Request | None = None) -> tuple[str, str]:
    access_token = create_access_token(user.id, user.role.value)
    refresh_token = create_refresh_token(user.id)
    session = UserSession(
        user_id=user.id,
        refresh_token=refresh_token,
        expires_at=now_utc() + timedelta(days=settings.refresh_token_expire_days),
        ip_address=request.client.host if request and request.client else None,
        user_agent=request.headers.get("user-agent") if request else None,
    )
    db.add(session)
    db.flush()
    return access_token, refresh_token


def _end_sessions(db: Session, user: User) -> None:
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))


def change_password(db: Session, user: User, current_password: str, new_password: str) -> None:
    if not verify_password(current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    if new_password in {current_password, PUBLISHED_PASSWORD}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose a password you have not used here before")
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    _end_sessions(db, user)


def issue_one_time_password(db: Session, user: User) -> str:
    """Give the user a random password that only works until they choose their own."""
    password = secrets.token_urlsafe(12)
    user.password_hash = hash_password(password)
    user.must_change_password = True
    _end_sessions(db, user)
    return password


def ensure_default_users(db: Session, demo_mode: bool) -> dict[str, str]:
    """
    Create the first accounts, or replace the published password on existing ones.

    Returns the new one-time passwords by email. They are not stored anywhere else.
    """
    if db.execute(select(User.id).limit(1)).first():
        emails = [ADMIN_EMAIL, *(email for email, _, _ in DEMO_ACCOUNTS)]
        users = [
            user for user in db.execute(select(User).where(User.email.in_(emails))).scalars()
            if verify_password(PUBLISHED_PASSWORD, user.password_hash)
        ]
    else:
        accounts = [(ADMIN_EMAIL, "SOC Administrator", UserRole.ADMIN), *(DEMO_ACCOUNTS if demo_mode else [])]
        users = [
            create_user(db, UserCreate(email=email, password=secrets.token_urlsafe(32), full_name=name, role=role))
            for email, name, role in accounts
        ]
    issued = {user.email: issue_one_time_password(db, user) for user in users}
    db.commit()
    return issued
