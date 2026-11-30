"""Retrieval eval - no Claude calls, costs nothing. Is the right policy section in the top 4?
Compares keyword-only (BM25), vector-only and hybrid search.   Run:  python -m evals.retrieval"""
from app.rag.documents import load_chunks
from app.rag.retriever import CANDIDATES, RERANK_MODEL, TOP_K, build_retriever, make_bm25, search
from app.rag.store import vector_store

# (query, acceptable sections). Half use the policy's own words, half are paraphrases.
QUERIES = [
    ("who must be told when a book breaches its limit", {"ESC-2.1"}),
    ("I blew through my DV01 limit, who do I call", {"ESC-2.1"}),
    ("record the breach in the breach register", {"ESC-2.2"}),
    ("breach still open at the close of business", {"ESC-2.3"}),
    ("same book breached three times this month", {"ESC-2.4", "LIM-4"}),
    ("active vs passive breach", {"ESC-3"}),
    ("how can a book get back under its limit", {"ESC-4"}),
    ("DV01 limit for money market books", {"LIM-2.2"}),
    ("how big can my FX book's risk get", {"LIM-2.2", "LIM-2.3"}),
    ("warning level before the limit", {"LIM-2.3"}),
    ("can I raise my limit for a few days", {"LIM-3.2"}),
    ("temporary limit increase approval", {"LIM-3.2"}),
    ("what exactly counts as a breach", {"LIM-3.1"}),
    ("unexplained PnL investigation deadline", {"PNL-3"}),
    ("PnL that the drivers don't account for", {"PNL-3"}),
    ("what is carry", {"PNL-2.2"}),
    ("money made from time passing", {"PNL-2.2"}),
    ("trade booked late", {"BKG-2", "BKG-1"}),
    ("fixing a trade after it was booked", {"BKG-3"}),
    ("what does headroom mean", {"GLO-5"}),
    ("define basis point", {"GLO-2"}),
    ("the same booking event arrives twice", {"BKG-4"}),
]


def ids(docs) -> list[str]:
    out = []
    for d in docs:
        sid = d.metadata["section_id"] if hasattr(d, "metadata") else d["section_id"]
        if sid not in out:
            out.append(sid)
    return out[:TOP_K]


def main() -> None:
    chunks = list(load_chunks())
    bm25 = make_bm25(chunks)
    vec = vector_store().as_retriever(search_kwargs={"k": TOP_K})
    hybrid = build_retriever(vector_retriever=vec)
    wide = build_retriever(vector_retriever=vector_store().as_retriever(search_kwargs={"k": CANDIDATES}), k=CANDIDATES)
    methods = {"BM25 only": lambda q: ids(bm25.invoke(q)),
               "Vectors only": lambda q: ids(vec.invoke(q)),
               "Hybrid (RRF)": lambda q: ids(search(q, retriever=hybrid, rerank=False)),
               "Hybrid + rerank": lambda q: ids(search(q, retriever=wide, rerank=True))}

    hits = {m: 0 for m in methods}
    first = {m: 0 for m in methods}
    misses = {m: [] for m in methods}
    for q, expected in QUERIES:
        for m, fn in methods.items():
            got = fn(q)
            if expected & set(got):
                hits[m] += 1
                first[m] += got[0] in expected
            else:
                misses[m].append((q, sorted(expected), got))

    n = len(QUERIES)
    print(f"\nRetrieval eval: {n} queries, top {TOP_K} (reranker: {RERANK_MODEL} over {CANDIDATES} candidates)\n")
    print(f"{'Method':<16} {'Recall@4':>9} {'Top-1':>7}")
    for m in methods:
        print(f"{m:<16} {hits[m] / n:>8.0%} {first[m] / n:>7.0%}   ({hits[m]}/{n})")
    for m in methods:
        for q, exp, got in misses[m]:
            print(f"  miss [{m}] {q!r}: expected {exp}, got {got}")


if __name__ == "__main__":
    main()
