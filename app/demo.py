"""Self-service demo access: someone enters their email and gets a temporary password from Cognito straight
away, without waiting for an invite. Demo users are limited, because every question costs real money:

  - DEMO_DAILY_QUESTIONS model requests per demo user per day (Toronto day), default 10
  - DEMO_GLOBAL_DAILY model requests for ALL demo users together per day, default 100
  - access ends DEMO_DAYS after sign-up, default 7
  - sign-ups: DEMO_SIGNUPS_PER_IP per IP and DEMO_SIGNUPS_PER_DAY in total, per 24 hours (defaults 3 and 20)

Owning the email is proven by the temporary password Cognito sends to it. Invited users (you, collaborators)
are not in the demo group and have no limits."""
import os
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.tables import DemoSignupRow, LlmRequestRow

GROUP = "demo"
TORONTO = ZoneInfo("America/Toronto")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}$")
GENERIC_OK = "Check your email: a temporary password is on its way. It can take a minute or two."


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, default))


def enabled() -> bool:
    return os.getenv("DEMO_SIGNUP_ENABLED", "false").strip().lower() == "true"


def start_of_today() -> datetime:
    """Midnight in Toronto, as UTC: quotas reset when the desk's day starts."""
    return datetime.combine(datetime.now(TORONTO).date(), time.min, tzinfo=TORONTO).astimezone(timezone.utc)


def _as_utc(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)      # SQLite (tests) drops the timezone


class DemoSignupRequest(BaseModel):
    email: str


def client_ip(request: Request) -> str:
    """CloudFront puts the visitor's address first in X-Forwarded-For; the load balancer appends its own."""
    forwarded = request.headers.get("x-forwarded-for", "")
    return (forwarded.split(",")[0].strip() or (request.client.host if request.client else ""))[:64]


def _cognito():
    import boto3

    return boto3.client("cognito-idp", region_name=os.environ["COGNITO_REGION"])


def create_demo_user(email: str) -> str:
    """Cognito user in the demo group; Cognito emails the temporary password. Returns the Cognito username."""
    pool, idp = os.environ["COGNITO_USER_POOL_ID"], _cognito()
    user = idp.admin_create_user(
        UserPoolId=pool, Username=email, DesiredDeliveryMediums=["EMAIL"],
        UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])["User"]
    idp.admin_add_user_to_group(UserPoolId=pool, Username=user["Username"], GroupName=GROUP)
    return user["Username"]


def signup(body: DemoSignupRequest, request: Request, db: Session) -> dict:
    if not enabled():
        raise HTTPException(404, "Demo sign-up is not available.")
    email = body.email.strip().lower()
    if not EMAIL.match(email) or len(email) > 254:
        raise HTTPException(422, "Enter a valid email address.")
    since, ip = datetime.now(timezone.utc) - timedelta(days=1), client_ip(request)
    recent = select(func.count()).select_from(DemoSignupRow).where(DemoSignupRow.created_at >= since)
    if db.scalar(recent.where(DemoSignupRow.ip == ip)) >= _int("DEMO_SIGNUPS_PER_IP", 3):
        raise HTTPException(429, "Too many demo sign-ups from your network today. Try again tomorrow.")
    if db.scalar(recent) >= _int("DEMO_SIGNUPS_PER_DAY", 20):
        raise HTTPException(429, "The demo is full for today. Try again tomorrow, or request full access.")
    if db.get(DemoSignupRow, email):
        return {"message": GENERIC_OK}           # same answer either way: don't reveal who has signed up
    try:
        username = create_demo_user(email)
    except Exception as e:                        # already a user (invited earlier) or Cognito refused
        if type(e).__name__ != "UsernameExistsException" and "UsernameExists" not in str(e):
            raise HTTPException(502, "We couldn't create your demo account. Try again in a few minutes.")
        return {"message": GENERIC_OK}
    db.add(DemoSignupRow(email=email, username=username, ip=ip))
    db.commit()
    return {"message": GENERIC_OK}


def status(username: str, groups, db: Session) -> dict | None:
    """What a demo user has left today, or None for everyone else."""
    if GROUP not in groups:
        return None
    row = db.scalar(select(DemoSignupRow).where(DemoSignupRow.username == username))
    expires = _as_utc(row.created_at) + timedelta(days=_int("DEMO_DAYS", 7)) if row else None
    used = db.scalar(select(func.count()).select_from(LlmRequestRow).where(
        LlmRequestRow.username == username, LlmRequestRow.created_at >= start_of_today()))
    limit = _int("DEMO_DAILY_QUESTIONS", 10)
    return {"daily_limit": limit, "used_today": used, "left_today": max(limit - used, 0),
            "expires": expires.astimezone(TORONTO).date().isoformat() if expires else None,
            "expired": bool(expires and datetime.now(timezone.utc) >= expires)}


def check_quota(request: Request, db: Session = Depends(get_db)) -> None:
    """Dependency on every endpoint that calls the model. Does nothing for non-demo users."""
    user = getattr(request.state, "user", None)
    if user is None or GROUP not in user.groups:
        return
    s = status(user.username, user.groups, db)
    if s["expired"]:
        raise HTTPException(403, "Your demo access has ended. Request full access from the sign-in page.")
    if s["left_today"] <= 0:
        raise HTTPException(429, f"You've used today's {s['daily_limit']} demo questions. They reset at midnight (Toronto).")
    demo_users = select(DemoSignupRow.username)
    everyone = db.scalar(select(func.count()).select_from(LlmRequestRow).where(
        LlmRequestRow.username.in_(demo_users), LlmRequestRow.created_at >= start_of_today()))
    if everyone >= _int("DEMO_GLOBAL_DAILY", 100):
        raise HTTPException(429, "The demo has reached today's limit for all users. Try again tomorrow.")
