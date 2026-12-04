"""Login check for every API route, using Amazon Cognito access tokens.

AUTH_ENABLED=false (the default) keeps local development and tests working without AWS: every request runs
as the user "local-dev". In the cloud AUTH_ENABLED=true, and a request without a valid token gets 401.

The check lives in FastAPI itself, not only in the frontend: hiding pages in React is not security, because
anyone can call /ask directly."""
import os
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import HTTPException, Request

# FastAPI serves its docs pages outside app dependencies; they only describe the API, never return data.
PUBLIC = {"/health", "/", "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect",
          "/demo-signup"}   # self-service demo sign-up: rate-limited in app/demo.py

# Who is making the current request, so the audit log can record it.
current_username: ContextVar[str] = ContextVar("current_username", default="")


@dataclass(frozen=True)
class User:
    sub: str
    username: str
    groups: tuple[str, ...] = ()


LOCAL_USER = User(sub="local", username="local-dev")


def enabled() -> bool:
    return os.getenv("AUTH_ENABLED", "false").strip().lower() == "true"


def issuer() -> str:
    return (f"https://cognito-idp.{os.environ['COGNITO_REGION']}.amazonaws.com/"
            f"{os.environ['COGNITO_USER_POOL_ID']}")


@lru_cache
def _jwks(url: str) -> jwt.PyJWKClient:
    """Cognito's public signing keys, fetched once and cached (keys rotate rarely)."""
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def verify(token: str) -> User:
    """Signature (Cognito's key), expiry, issuer (our user pool), and that it is an ACCESS token issued
    to OUR app client. Cognito access tokens carry client_id instead of aud."""
    iss = issuer()
    try:
        key = _jwks(f"{iss}/.well-known/jwks.json").get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=iss,
                            options={"require": ["exp", "iss", "sub"]})
    except jwt.PyJWTError as e:
        raise _unauthorized(f"Invalid or expired token ({e.__class__.__name__}). Please sign in again.")
    if claims.get("token_use") != "access":
        raise _unauthorized("Send the access token, not the ID token.")
    if claims.get("client_id") != os.environ["COGNITO_CLIENT_ID"]:
        raise _unauthorized("This token was issued to a different app.")
    return User(sub=claims["sub"], username=claims.get("username", claims["sub"]),
                groups=tuple(claims.get("cognito:groups", [])))


async def require_user(request: Request) -> User | None:
    """App-wide dependency. async on purpose: the context variable set here is then visible to the
    endpoint, which FastAPI runs in a thread copied from this context."""
    if not enabled():
        user = LOCAL_USER
    elif request.url.path in PUBLIC or request.method == "OPTIONS":
        return None
    else:
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            raise _unauthorized("Sign in required.")
        user = verify(header[7:].strip())
    request.state.user = user
    current_username.set(user.username)
    return user
