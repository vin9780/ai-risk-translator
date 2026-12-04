"""Login check with a local RSA key standing in for Cognito, so no AWS is needed."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import auth
from app.main import app

client = TestClient(app)
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
POOL, CLIENT, REGION = "us-east-1_TEST", "test-client-id", "us-east-1"
ISS = f"https://cognito-idp.{REGION}.amazonaws.com/{POOL}"


class FakeJwks:
    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": KEY.public_key()})()


@pytest.fixture(autouse=True)
def cognito(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("COGNITO_REGION", REGION)
    monkeypatch.setenv("COGNITO_USER_POOL_ID", POOL)
    monkeypatch.setenv("COGNITO_CLIENT_ID", CLIENT)
    monkeypatch.setattr(auth, "_jwks", lambda url: FakeJwks())


def token(key=None, **overrides):
    claims = {"sub": "u-123", "username": "vineel", "iss": ISS, "client_id": CLIENT, "token_use": "access",
              "exp": int(time.time()) + 600, "cognito:groups": ["trader"]}
    claims.update(overrides)
    return jwt.encode(claims, key or KEY, algorithm="RS256")


def get(path, tok=None):
    return client.get(path, headers={"Authorization": f"Bearer {tok}"} if tok else {})


def test_health_and_docs_stay_public():
    assert get("/health").status_code == 200
    assert get("/openapi.json").status_code == 200


def test_no_token_is_rejected():
    r = get("/jobs")
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_valid_token_gets_in_and_shows_who():
    assert get("/jobs", token()).status_code == 200
    assert get("/me", token()).json() == {"username": "vineel", "groups": ["trader"], "auth_enabled": True,
                                         "demo": None}   # not a demo user: no limits


@pytest.mark.parametrize("bad", [
    {"exp": int(time.time()) - 10},                          # expired
    {"client_id": "someone-elses-app"},                      # issued to another app
    {"token_use": "id"},                                     # ID token instead of access token
    {"iss": "https://cognito-idp.us-east-1.amazonaws.com/other_pool"},
])
def test_bad_tokens_are_rejected(bad):
    assert get("/jobs", token(**bad)).status_code == 401


def test_token_signed_by_another_key_is_rejected():
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert get("/jobs", token(key=other)).status_code == 401


def test_every_route_needs_a_token():
    """Guards against a new endpoint being added without protection."""
    open_routes = []
    for route in app.routes:
        path = getattr(route, "path", "")
        if path in auth.PUBLIC or "{" in path:
            continue
        for method in getattr(route, "methods", set()) - {"HEAD", "OPTIONS"}:
            if client.request(method, path).status_code != 401:
                open_routes.append(f"{method} {path}")
    assert open_routes == []


def test_audit_records_who_asked(monkeypatch):
    from app.audit import Tracker, save
    from app.db import SessionLocal
    from app.tables import LlmRequestRow
    auth.current_username.set("vineel")
    t = Tracker(endpoint="ask", subject="who am I?")
    save(t, "claude", "an answer")
    with SessionLocal() as db:
        assert db.get(LlmRequestRow, t.request_id).username == "vineel"


def test_database_url_built_from_secret_fields(monkeypatch):
    """On AWS the RDS secret arrives as separate fields; special characters in the password must survive."""
    from app.db import _database_url
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_HOST", "db.example.internal")
    monkeypatch.setenv("DB_USER", "risk")
    monkeypatch.setenv("DB_PASSWORD", "p@ss:w/rd#1")
    monkeypatch.setenv("DB_NAME", "risk")
    assert _database_url() == "postgresql+psycopg://risk:p%40ss%3Aw%2Frd%231@db.example.internal:5432/risk"
