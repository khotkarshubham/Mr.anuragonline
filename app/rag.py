"""Knowledge base indexing and two-stage retrieval (vector search, then rerank)."""
import hashlib, logging
import numpy as np
from pypdf import PdfReader
from . import db, nvidia
from .config import get_settings

log = logging.getLogger("rag")

def split(text: str, size: int = 1200, overlap: int = 200) -> list[str]:
    text = text.strip()
    step = size - overlap
    return [text[i:i + size] for i in range(0, max(len(text) - overlap, 1), step) if text]

def _read(path):
    if path.suffix.lower() == ".pdf":
        return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)
    return path.read_text(encoding="utf-8", errors="ignore")

def index():
    s = get_settings()
    files = sorted(p for p in s.knowledge_dir.rglob("*") if p.suffix.lower() in {".md", ".txt", ".pdf"})
    h = hashlib.sha256(s.embed_model.encode())
    for f in files:
        h.update(f.name.encode() + f.read_bytes())
    digest = h.hexdigest()
    with db.connect() as con:
        row = con.execute("SELECT value FROM meta WHERE key='kb'").fetchone()
        if row and row[0] == digest:
            return
    items = [(f.name, c) for f in files for c in split(_read(f))]
    vectors = nvidia.embed([t for _, t in items], "passage") if items else []
    with db.connect() as con:
        con.execute("DELETE FROM chunks")
        con.executemany("INSERT INTO chunks(source,text,embedding) VALUES(?,?,?)",
                        [(n, t, v.tobytes()) for (n, t), v in zip(items, vectors)])
        con.execute("INSERT OR REPLACE INTO meta VALUES('kb',?)", (digest,))
    log.info("indexed %d chunks from %d files", len(items), len(files))

def nearest(query_vec: np.ndarray, rows: list, k: int) -> list:
    rows = [r for r in rows if r["embedding"] and len(r["embedding"]) == query_vec.size * 4]
    if not rows:
        return []
    matrix = np.stack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])
    return [rows[i] for i in np.argsort(-(matrix @ query_vec))[:k]]

def best(query: str, texts: list[str]) -> list[str]:
    k = get_settings().rerank_k
    if len(texts) <= 1:
        return texts
    try:
        return [texts[i] for i in nvidia.rerank(query, texts)[:k]]
    except Exception:
        log.exception("rerank failed, using vector order")
        return texts[:k]

def search(query: str, query_vec: np.ndarray) -> list[str]:
    with db.connect() as con:
        rows = con.execute("SELECT text, embedding FROM chunks").fetchall()
    return best(query, [r["text"] for r in nearest(query_vec, rows, get_settings().retrieve_k)])
