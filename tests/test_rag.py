"""RAG tests. A fake embedding model stands in for the real one, so tests need no model download or pgvector.
Retrieval QUALITY with the real model is measured by the eval suite (Step 9), not here."""
import re
from types import SimpleNamespace as NS

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.vectorstores import InMemoryVectorStore

from app.ask import answer_question
from app.db import SessionLocal
from app.rag import retriever as rag
from app.rag.documents import load_chunks
from app.risk_data import TYPE_LIMITS


@pytest.fixture
def fake_retriever(monkeypatch):
    store = InMemoryVectorStore(DeterministicFakeEmbedding(size=64))
    store.add_documents(list(load_chunks()))
    r = rag.build_retriever(vector_retriever=store.as_retriever(search_kwargs={"k": rag.TOP_K}))
    monkeypatch.setattr(rag, "default_retriever", lambda: r)
    return r


def test_every_section_becomes_a_chunk_with_its_source():
    chunks = load_chunks()
    ids = [c.metadata["section_id"] for c in chunks]
    assert len(ids) == len(set(ids)) == 34
    assert all(c.metadata["document"] and c.metadata["heading"] for c in chunks)


def test_policy_limits_match_the_risk_engine():
    """The documents and the code must never disagree about the limits."""
    text = next(c.page_content for c in load_chunks() if c.metadata["section_id"] == "LIM-2.2")
    found = {m.group(1): int(m.group(2).replace(",", "")) for m in re.finditer(r"(\w+)(?: \([^)]*\))? books: DV01 limit of ([\d,]+)", text)}
    assert found == TYPE_LIMITS


def test_exact_codes_are_found_by_keyword_search(fake_retriever):
    hits = rag.search("ESC-2.3")
    assert "ESC-2.3" in [h["section_id"] for h in hits]


def test_search_returns_unique_sections_best_first(fake_retriever):
    hits = rag.search("who must be told about a breach and by when")
    ids = [h["section_id"] for h in hits]
    assert len(ids) == len(set(ids)) <= rag.TOP_K
    assert all({"section_id", "document", "heading", "text"} <= h.keys() for h in hits)


# ---------- the tool loop with policies ----------
def text(t):
    return NS(type="text", text=t)


def tool_use(name, args, id="tu_1"):
    return NS(type="tool_use", id=id, name=name, input=args)


def reply(*blocks, stop="end_turn"):
    return NS(content=list(blocks), stop_reason=stop)


class FakeClaude:
    def __init__(self, *responses):
        self.responses = list(responses)

    def __call__(self, **kwargs):
        return self.responses.pop(0)


def ask(fake, q="What do I do when TOR_FX breaches its limit?"):
    with SessionLocal() as db:
        return answer_question(db, q, "test_tor", create=fake)


def test_policy_answer_with_valid_citation(fake_retriever):
    fake = FakeClaude(
        reply(tool_use("search_policies", {"query": "ESC-2.1 notify desk head"}), stop="tool_use"),
        reply(text("Tell the desk head within 15 minutes and don't add risk until there's a plan [ESC-2.1].")),
    )
    r = ask(fake)
    assert r.source == "claude"
    assert [s.section_id for s in r.sources] == ["ESC-2.1"]


def test_made_up_citation_is_rejected(fake_retriever):
    fake = FakeClaude(
        reply(tool_use("search_policies", {"query": "ESC-2.1"}), stop="tool_use"),
        reply(text("Notify the desk head [ESC-9.9].")),
        reply(text("Notify the desk head [ESC-9.9].")),
    )
    assert ask(fake).source == "fallback"


def test_number_not_in_policy_is_rejected(fake_retriever):
    fake = FakeClaude(
        reply(tool_use("search_policies", {"query": "ESC-2.1"}), stop="tool_use"),
        reply(text("Tell the desk head within 30 minutes [ESC-2.1].")),
        reply(text("Tell the desk head within 45 minutes [ESC-2.1].")),
    )
    assert ask(fake).source == "fallback"


def test_risk_data_and_policy_combined(fake_retriever):
    with SessionLocal() as db:
        from app.tools import run_tool
        d = run_tool(db, "get_book_detail", {"book": "TOR_FX"})
    fake = FakeClaude(
        reply(tool_use("get_book_detail", {"book": "TOR_FX"}), stop="tool_use"),
        reply(tool_use("search_policies", {"query": "ESC-2.1 breach"}, id="tu_2"), stop="tool_use"),
        reply(text(f"TOR_FX is over its limit by {d['over_by']:,.2f}, so tell the desk head within 15 minutes [ESC-2.1].")),
    )
    r = ask(fake)
    assert r.source == "claude" and [c.name for c in r.tool_calls] == ["get_book_detail", "search_policies"]


def test_falls_back_to_keyword_search_if_vectors_unavailable(monkeypatch):
    class Broken:
        def invoke(self, q):
            raise RuntimeError("database down")
    monkeypatch.setattr(rag, "default_retriever", lambda: Broken())
    assert "LIM-3.2" in [h["section_id"] for h in rag.search("LIM-3.2 temporary limit increase")]


def test_tokenizer_matches_case_and_punctuation():
    from app.rag.retriever import tokenize
    assert tokenize("What does Headroom mean?") == ["headroom", "mean"]
    assert "esc-2.1" in tokenize("see ESC-2.1, the first step")


def test_keyword_search_finds_headroom_definition():
    from app.rag.documents import load_chunks
    from app.rag.retriever import make_bm25
    top = [d.metadata["section_id"] for d in make_bm25(list(load_chunks())).invoke("what does headroom mean")]
    assert "GLO-5" in top[:2]          # was missing entirely before the tokenizer fix
