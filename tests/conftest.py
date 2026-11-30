"""Tests run against an in-memory SQLite database, so they need no Docker and stay fast.
DATABASE_URL must be set before anything imports app.db."""
import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["RERANK"] = "0"            # tests never download the reranker model; reranking is tested with a fake scorer

from app.seed import init_db  # noqa: E402

init_db()
