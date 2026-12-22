"""Retrieval-Augmented Generation: TF-IDF retrieval over the markdown knowledge base."""
import re
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer, ENGLISH_STOP_WORDS
from sklearn.metrics.pairwise import cosine_similarity
import config

KB_DIR = config.DATA_DIR / "knowledge"
MIN_COVERAGE = 0.5   # at least half of the query's content words must appear in the chunk


def _stem(w: str) -> str:
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    else:
        for suf in ("ing", "ed", "es", "s"):
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                w = w[: -len(suf)]
                break
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    return w


def _terms(text: str) -> set:
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in ENGLISH_STOP_WORDS}


class KnowledgeBase:
    def __init__(self, kb_dir: Path = KB_DIR):
        self.chunks = []
        for f in sorted(kb_dir.glob("*.md")):
            self.chunks.extend(self._split(f))
        texts = [f'{c["doc"]} {c["section"]} {c["text"]}' for c in self.chunks]
        self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        self.matrix = self.vectorizer.fit_transform(texts)
        for c, t in zip(self.chunks, texts):
            c["terms"] = _terms(t)

    @staticmethod
    def _split(path: Path):
        raw = path.read_text(encoding="utf-8")
        doc_title = re.search(r"(?m)^# (.+)$", raw).group(1).strip()
        source_note = re.search(r"(?m)^> (.+)$", raw)
        source_note = source_note.group(1).strip() if source_note else ""
        chunks = []
        for part in re.split(r"(?m)^## ", raw)[1:]:
            section, _, body = part.partition("\n")
            chunks.append({
                "doc": doc_title, "section": section.strip(), "text": body.strip(),
                "source_file": path.name, "source_note": source_note,
            })
        return chunks

    def search(self, query: str, k: int = config.RAG_TOP_K, min_score: float = config.RAG_MIN_SCORE):
        if not query.strip():
            return []
        sims = cosine_similarity(self.vectorizer.transform([query]), self.matrix)[0]
        q_terms = _terms(query)
        ranked = sorted(range(len(sims)), key=lambda i: sims[i], reverse=True)
        hits = []
        for i in ranked:
            if sims[i] < min_score:
                break
            c = self.chunks[i]
            coverage = len(q_terms & c["terms"]) / len(q_terms) if q_terms else 0
            if coverage >= MIN_COVERAGE:
                hits.append({**c, "score": round(float(sims[i]), 3), "coverage": round(coverage, 2)})
            if len(hits) == k:
                break
        return hits


_kb = None
def get_kb() -> KnowledgeBase:
    global _kb
    if _kb is None:
        _kb = KnowledgeBase()
    return _kb
