"""Load the policy documents and split them into chunks - one chunk per policy section."""
import re
from functools import lru_cache
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

POLICY_DIR = Path(__file__).resolve().parents[2] / "docs" / "policies"
SECTION = re.compile(r"^([A-Z]{2,5}-\d+(?:\.\d+)?)\s+(.*)$")      # "ESC-2.1 First 15 minutes: ..."

_by_header = MarkdownHeaderTextSplitter([("#", "title"), ("##", "section")], strip_headers=True)
_long = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=120)   # only for unusually long sections


@lru_cache
def load_chunks() -> tuple[Document, ...]:
    """Each chunk carries where it came from, so answers can cite '[ESC-2.1]'.
    The title and heading are also put into the text, so both search methods can match on them."""
    chunks: list[Document] = []
    for path in sorted(POLICY_DIR.glob("*.md")):
        for part in _by_header.split_text(path.read_text()):
            m = SECTION.match(part.metadata.get("section", ""))
            if not m:
                continue                                    # the intro line under the title isn't a section
            section_id, heading = m.groups()
            title = part.metadata["title"]
            for i, piece in enumerate(_long.split_text(part.page_content)):
                chunks.append(Document(
                    id=f"{section_id}#{i}",
                    page_content=f"{title} - {section_id} {heading}\n{piece}",
                    metadata={"section_id": section_id, "heading": heading, "document": title, "file": path.name},
                ))
    return tuple(chunks)
