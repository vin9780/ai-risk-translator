"""Database connection. PostgreSQL in Docker locally, RDS on AWS later; SQLite in-memory for tests."""
import os
from collections.abc import Iterator

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

load_dotenv()

def _database_url() -> str:
    """DATABASE_URL locally; on AWS the RDS secret's fields arrive as DB_HOST, DB_USER, DB_PASSWORD... (ECS
    injects them from Secrets Manager), so the password never appears in config or code."""
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    if os.getenv("DB_HOST"):
        from urllib.parse import quote_plus
        return (f"postgresql+psycopg://{quote_plus(os.environ['DB_USER'])}:{quote_plus(os.environ['DB_PASSWORD'])}"
                f"@{os.environ['DB_HOST']}:{os.getenv('DB_PORT', '5432')}/{os.getenv('DB_NAME', 'risk')}")
    return "postgresql+psycopg://risk:risk@localhost:5432/risk"


DATABASE_URL = _database_url()

if DATABASE_URL.startswith("sqlite"):
    # One shared in-memory database across threads (used by the tests).
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False}, poolclass=StaticPool)
else:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
