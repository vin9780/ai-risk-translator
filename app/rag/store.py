"""Vector store: embeddings in PostgreSQL via pgvector (same database as the trades)."""
from functools import lru_cache

from langchain_core.embeddings import Embeddings

from app.db import DATABASE_URL

COLLECTION = "policies"
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"      # small local model (384 dims), no API key, runs on CPU


@lru_cache
def embeddings() -> Embeddings:
    from langchain_community.embeddings import FastEmbedEmbeddings
    return FastEmbedEmbeddings(model_name=EMBEDDING_MODEL)


def vector_store(pre_delete: bool = False, emb: Embeddings | None = None):
    from langchain_postgres import PGVector
    return PGVector(
        embeddings=emb or embeddings(),
        connection=DATABASE_URL,
        collection_name=COLLECTION,
        use_jsonb=True,
        pre_delete_collection=pre_delete,        # re-ingesting replaces the old vectors
    )
