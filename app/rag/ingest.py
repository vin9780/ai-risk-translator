"""Embed the policy chunks and store them in pgvector.  Run:  python -m app.rag.ingest
Documents are embedded OFFLINE, once (and again whenever a policy changes) - never per question."""
from app.rag.documents import load_chunks
from app.rag.store import EMBEDDING_MODEL, vector_store


def main() -> None:
    chunks = list(load_chunks())
    print(f"embedding {len(chunks)} chunks with {EMBEDDING_MODEL} (first run downloads the model, ~130 MB)")
    store = vector_store(pre_delete=True)
    store.add_documents(chunks, ids=[c.id for c in chunks])
    sections = sorted({c.metadata["section_id"] for c in chunks})
    print(f"stored {len(chunks)} chunks from {len(sections)} sections in collection 'policies'")
    from app.rag.retriever import RERANK_MODEL, USE_RERANK, reranker
    if USE_RERANK:
        reranker()                                          # first run downloads the reranker model too
        print(f"reranker ready: {RERANK_MODEL}")


if __name__ == "__main__":
    main()
