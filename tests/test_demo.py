"""Self-service demo access: sign-up limits, daily question quota and expiry. Cognito is faked; no AWS needed."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import auth, demo
from app.audit import Tracker, save
from app.db import SessionLocal
from app.main import app
from app.tables import DemoSignupRow, LlmRequestRow

client = TestClient(app)


@pytest.fixture(autouse=True)
def demo_on(monkeypatch):
    monkeypatch.setenv("DEMO_SIGNUP_ENABLED", "true")
    monkeypatch.setenv("COGNITO_REGION", "us-east-1")
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "pool")
    created = []
    monkeypatch.setattr(demo, "create_demo_user", lambda email: created.append(email) or f"uuid-{email}")
    yield created
    with SessionLocal() as db:
        db.query(DemoSignupRow).delete()
        db.query(LlmRequestRow).filter(LlmRequestRow.username.like("uuid-%")).delete(synchronize_session=False)
        db.commit()


def sign_up(email, ip="1.2.3.4"):
    return client.post("/demo-signup", json={"email": email}, headers={"X-Forwarded-For": f"{ip}, 10.0.0.1"})


def test_signup_creates_a_demo_user_and_remembers_it(demo_on):
    r = sign_up("Recruiter@Example.com")
    assert r.status_code == 200 and "temporary password" in r.json()["message"]
    assert demo_on == ["recruiter@example.com"]
    with SessionLocal() as db:
        row = db.get(DemoSignupRow, "recruiter@example.com")
        assert (row.username, row.ip) == ("uuid-recruiter@example.com", "1.2.3.4")


def test_same_email_twice_gets_the_same_answer_and_no_second_account(demo_on):
    first, second = sign_up("a@example.com"), sign_up("a@example.com")
    assert first.json() == second.json()
    assert demo_on == ["a@example.com"]


def test_bad_email_is_rejected():
    assert sign_up("not-an-email").status_code == 422


def test_per_ip_and_daily_signup_limits(monkeypatch):
    monkeypatch.setenv("DEMO_SIGNUPS_PER_IP", "2")
    monkeypatch.setenv("DEMO_SIGNUPS_PER_DAY", "3")
    assert sign_up("1@example.com").status_code == 200
    assert sign_up("2@example.com").status_code == 200
    assert sign_up("3@example.com").status_code == 429                  # third from the same IP
    assert sign_up("3@example.com", ip="5.6.7.8").status_code == 200
    assert sign_up("4@example.com", ip="9.9.9.9").status_code == 429    # 3 in total today


def test_signup_is_off_unless_enabled(monkeypatch):
    monkeypatch.setenv("DEMO_SIGNUP_ENABLED", "false")
    assert sign_up("x@example.com").status_code == 404


def _demo_user(email="d@example.com", days_ago=0):
    with SessionLocal() as db:
        db.add(DemoSignupRow(email=email, username=f"uuid-{email}", ip="",
                             created_at=datetime.now(timezone.utc) - timedelta(days=days_ago)))
        db.commit()
    return auth.User(sub="s", username=f"uuid-{email}", groups=("demo",))


def _asked(username, n):
    for _ in range(n):
        auth.current_username.set(username)
        save(Tracker(endpoint="ask", subject="q", request_id=uuid.uuid4().hex[:12]), "claude", "a")


def _check(user):
    request = type("R", (), {"state": type("S", (), {"user": user})()})()
    with SessionLocal() as db:
        demo.check_quota(request, db)


def test_demo_user_gets_daily_questions_then_429(monkeypatch):
    monkeypatch.setenv("DEMO_DAILY_QUESTIONS", "3")
    user = _demo_user()
    _asked(user.username, 2)
    _check(user)                                                        # 2 of 3 used: fine
    _asked(user.username, 1)
    with pytest.raises(Exception) as e:
        _check(user)
    assert e.value.status_code == 429
    with SessionLocal() as db:
        s = demo.status(user.username, user.groups, db)
    assert (s["used_today"], s["left_today"], s["expired"]) == (3, 0, False)


def test_demo_access_expires(monkeypatch):
    user = _demo_user(days_ago=8)
    with pytest.raises(Exception) as e:
        _check(user)
    assert e.value.status_code == 403


def test_all_demo_users_share_a_daily_cap(monkeypatch):
    monkeypatch.setenv("DEMO_GLOBAL_DAILY", "4")
    a, b = _demo_user("a@example.com"), _demo_user("b@example.com")
    _asked(a.username, 2)
    _asked(b.username, 2)
    with pytest.raises(Exception) as e:
        _check(a)                                                       # a has questions left, the demo doesn't
    assert e.value.status_code == 429


def test_invited_users_have_no_limits(monkeypatch):
    monkeypatch.setenv("DEMO_DAILY_QUESTIONS", "0")
    _check(auth.User(sub="s", username="vineel", groups=()))
    _check(None)
