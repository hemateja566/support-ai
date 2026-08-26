"""Knowledge-base loading, chunking, and deterministic BM25 retrieval.

Chunking follows DATA_SCHEMA.md guidance:
- split on `---` horizontal rules (major section boundaries)
- preserve heading hierarchy as chunk metadata
- keep table rows atomic-ish by never splitting a table mid-chunk

Retrieval is pure-Python BM25 — no network calls, fully deterministic.
"""
from __future__ import annotations

import json
import math
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .config import KB_DIR

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_HEADINGS_RE = re.compile(r"^(#{1,6})\s+(.*)$", re.MULTILINE)
_TABLE_LINE_RE = re.compile(r"^\s*\|")


@dataclass
class Chunk:
    doc_id: str
    path: str
    section: str
    heading_path: list[str]
    text: str
    tokens: list[str] = field(default_factory=list)


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _first_heading(text: str) -> str:
    m = _HEADINGS_RE.search(text)
    return m.group(2).strip() if m else "(untitled)"


def load_chunks(kb_dir: Path | None = None) -> list[Chunk]:
    kb_dir = kb_dir or KB_DIR
    chunks: list[Chunk] = []
    for md_file in sorted(kb_dir.rglob("*.md")):
        raw = md_file.read_text(encoding="utf-8")
        rel = md_file.relative_to(kb_dir).as_posix()
        sections = [s.strip() for s in re.split(r"\n---\s*\n", raw) if s.strip()]
        for i, sec in enumerate(sections):
            headings = _HEADINGS_RE.findall(sec[:2000])
            chunks.append(
                Chunk(
                    doc_id=f"{rel}#sec{i}",
                    path=rel,
                    section=_first_heading(sec),
                    heading_path=[h[1].strip() for h in headings[:4]],
                    text=sec,
                )
            )
    return chunks


class BM25Index:
    """Okapi BM25 over KB chunks. Deterministic and thread-safe after build."""

    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.chunks = chunks
        self.doc_tokens: list[list[str]] = []
        self.doc_len: list[int] = []
        self.df: dict[str, int] = {}
        for ch in chunks:
            toks = ch.tokens or _tokenize(ch.text)
            ch.tokens = toks
            self.doc_tokens.append(toks)
            self.doc_len.append(len(toks))
            for term in set(toks):
                self.df[term] = self.df.get(term, 0) + 1
        self.n_docs = len(chunks)
        self.avgdl = (sum(self.doc_len) / self.n_docs) if self.n_docs else 0.0
        # idf with BM25+ style floor to avoid negative idf on ultra-common terms
        self.idf = {
            term: math.log(1 + (self.n_docs - df + 0.5) / (df + 0.5))
            for term, df in self.df.items()
        }

    def score(self, query: str, index: int) -> float:
        q_terms = _tokenize(query)
        score = 0.0
        tf: dict[str, int] = {}
        for t in self.doc_tokens[index]:
            tf[t] = tf.get(t, 0) + 1
        dl = self.doc_len[index] or 1
        for t in q_terms:
            if t not in tf:
                continue
            idf = self.idf.get(t, 0.0)
            denom = tf[t] + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
            score += idf * (tf[t] * (self.k1 + 1)) / denom
        return score

    def search(self, query: str, top_k: int = 3) -> list[tuple[Chunk, float]]:
        scored = [(self.chunks[i], self.score(query, i)) for i in range(self.n_docs)]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return [(c, s) for c, s in scored[:top_k] if s > 0]


class KnowledgeBase:
    """Lazy singleton façade used by the triage pipeline."""

    _instance: "KnowledgeBase | None" = None
    _lock = threading.Lock()

    def __init__(self, kb_dir: Path | None = None) -> None:
        self.chunks = load_chunks(kb_dir)
        self.index = BM25Index(self.chunks)

    @classmethod
    def get(cls) -> "KnowledgeBase":
        with cls._lock:
            if cls._instance is None:
                cls._instance = KnowledgeBase()
            return cls._instance

    def retrieve(self, query: str, top_k: int = 3) -> list[dict]:
        results = []
        for chunk, score in self.index.search(query, top_k=top_k):
            results.append(
                {
                    "doc_id": chunk.doc_id,
                    "path": chunk.path,
                    "section": chunk.section,
                    "score": round(score, 4),
                    "excerpt": chunk.text[:600],
                }
            )
        return results

    def context_block(self, query: str, top_k: int = 3, max_chars: int = 2400) -> str:
        parts, total = [], 0
        for hit in self.retrieve(query, top_k=top_k):
            block = f"[{hit['path']} :: {hit['section']}]\n{hit['excerpt']}"
            if total + len(block) > max_chars:
                break
            parts.append(block)
            total += len(block)
        return "\n\n".join(parts)


def export_chunk_manifest(out_path: Path) -> None:
    """Utility: dump chunk metadata (useful for debugging retrieval quality)."""
    kb = KnowledgeBase.get()
    data = [
        {"doc_id": c.doc_id, "path": c.path, "section": c.section, "tokens": len(c.tokens)}
        for c in kb.chunks
    ]
    out_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
