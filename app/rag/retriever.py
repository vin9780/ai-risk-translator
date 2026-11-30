"""Hybrid search: BM25 (exact words, codes like 'ESC-2.1' or 'MMKT') + vectors (meaning, paraphrases),
merged with Reciprocal Rank Fusion by LangChain's EnsembleRetriever."""
import logging
import os
import re
from functools import lru_cache

from langchain_classic.retrievers import EnsembleRetriever
from langchain_community.retrievers import BM25Retriever
from langchain_core.retrievers import BaseRetriever

from app.rag.documents import load_chunks

TOP_K = 4
CANDIDATES = 10                                     # hybrid search gathers this many, the reranker picks TOP_K
RERANK_MODEL = os.getenv("RERANK_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")
USE_RERANK = os.getenv("RERANK", "1") != "0"
log = logging.getLogger("rag")

STOPWORDS = set("a an the is are was were be to of in on for and or what who whom how when do does did i my me "
                "we our you your it its this that with by at as can about".split())


def tokenize(text: str) -> list[str]:
    """BM25 tokens: lowercase, punctuation stripped, filler words dropped, codes like 'esc-2.1' kept whole.
    (LangChain's default only splits on spaces, so 'headroom' never matched 'Headroom' - found by the eval.)"""
    return [w for w in re.findall(r"[a-z0-9]+(?:[-.][a-z0-9]+)*", text.lower()) if w not in STOPWORDS]


def make_bm25(chunks, k: int = TOP_K) -> BM25Retriever:
    return BM25Retriever.from_documents(chunks, k=k, preprocess_func=tokenize)


def build_retriever(vector_retriever: BaseRetriever | None = None, k: int = TOP_K) -> EnsembleRetriever:
    chunks = list(load_chunks())
    bm25 = make_bm25(chunks, k)
    if vector_retriever is None:
        from app.rag.store import vector_store
        vector_retriever = vector_store().as_retriever(search_kwargs={"k": k})
    # The query is embedded at search time; BM25 runs alongside; RRF merges the two ranked lists.
    return EnsembleRetriever(retrievers=[bm25, vector_retriever], weights=[0.5, 0.5], id_key="section_id")


@lru_cache
def default_retriever() -> EnsembleRetriever:
    return build_retriever(k=CANDIDATES if USE_RERANK else TOP_K)


@lru_cache
def reranker():
    """Cross-encoder: reads the query and a section TOGETHER and scores relevance - slower than embeddings
    (which encode them separately) but more accurate, so it's used only on the few candidates."""
    from fastembed.rerank.cross_encoder import TextCrossEncoder
    return TextCrossEncoder(RERANK_MODEL)


def search(query: str, k: int = TOP_K, retriever: BaseRetriever | None = None,
           rerank: bool | None = None, scorer=None) -> list[dict]:
    """Top sections for a query, one hit per section, best first: hybrid search, then (optionally) reranking."""
    rerank = USE_RERANK if rerank is None else rerank
    try:
        docs = (retriever or default_retriever()).invoke(query)
    except Exception as e:
        # Vector side unavailable (database down, not ingested yet): degrade to keyword search only.
        log.error("hybrid search failed, using BM25 only: %s", e)
        docs = make_bm25(list(load_chunks()), CANDIDATES).invoke(query)

    unique, seen = [], set()
    for d in docs:
        if d.metadata["section_id"] not in seen:
            seen.add(d.metadata["section_id"])
            unique.append(d)

    if rerank and len(unique) > 1:
        try:
            scores = list((scorer or reranker()).rerank(query, [d.page_content for d in unique]))
            unique = [d for _, d in sorted(zip(scores, unique), key=lambda p: p[0], reverse=True)]
        except Exception as e:                       # model missing / failed to load: keep hybrid order
            log.error("reranker unavailable, using hybrid order: %s", e)

    return [{"section_id": d.metadata["section_id"], "document": d.metadata["document"],
             "heading": d.metadata["heading"], "text": d.page_content.split("\n", 1)[-1]} for d in unique[:k]]
