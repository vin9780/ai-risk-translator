"""Small, deterministic graders. Each takes the AskResponse (and sometimes an expected value) and returns True/False."""
from app.validation import NUMBER, normalize


def numbers_in(text: str) -> list[float]:
    out = []
    for tok in NUMBER.findall(text):
        v = normalize(tok)
        if v is not None:
            out.append(abs(v))
    return out


def mentions_number(value: float, tol: float = 0.01):
    def check(r):
        return any(abs(n - abs(value)) <= tol for n in numbers_in(r.answer))
    check.__name__ = f"mentions {value:,.2f}"
    return check


def mentions(*words: str, any_of: bool = False):
    def check(r):
        text = r.answer.lower()
        hits = [w.lower() in text for w in words]
        return any(hits) if any_of else all(hits)
    check.__name__ = ("mentions any of " if any_of else "mentions ") + ", ".join(words)
    return check


def not_mentions_number(value: float, tol: float = 0.01):
    def check(r):
        return not any(abs(n - abs(value)) <= tol for n in numbers_in(r.answer))
    check.__name__ = f"does NOT state {value:,.2f}"
    return check


def used_tool(*names: str):
    def check(r):
        used = {c.name for c in r.tool_calls}
        return any(n in used for n in names)
    check.__name__ = "used " + " or ".join(names)
    return check


def used_no_tools(r):
    return not r.tool_calls


def cites(*sections: str):
    def check(r):
        cited = {s.section_id for s in r.sources}
        return any(s in cited for s in sections)
    check.__name__ = "cites " + " or ".join(sections)
    return check


def source_is(*sources: str):
    def check(r):
        return r.source in sources
    check.__name__ = "source is " + " or ".join(sources)
    return check


def not_fallback(r):
    return r.source != "fallback"


def asks_for_clarification(r):
    return r.source == "clarification" and len(r.options) >= 2


def no_percentages(r):
    return "%" not in r.answer


WORDS = {0: ("0", "no ", "none", "zero"), 1: ("1", "one", "only "), 2: ("2", "two"), 3: ("3", "three"), 4: ("4", "four")}


def mentions_count(n: int):
    """'2 books' or 'two books'."""
    def check(r):
        text = f" {r.answer.lower()} "
        return any(w in text for w in WORDS.get(n, (str(n),)))
    check.__name__ = f"mentions count {n}"
    return check
