"""Local-first knowledge indexing with optional NVIDIA vectors."""
import hashlib, logging, re, threading, time
from collections import Counter
import numpy as np
from pypdf import PdfReader
from . import db, nvidia
from .config import get_settings

log = logging.getLogger("rag")
_state_lock = threading.Lock()
_index_lock = threading.Lock()
_state = {"knowledge": "starting", "chunks": 0}
_semantic_retry_at = 0.0

def _set_status(state, count):
    with _state_lock:
        _state.update(knowledge=state, chunks=count)

def status():
    with _state_lock:
        return dict(_state)

def split(text: str, size: int = 1200, overlap: int = 200) -> list[str]:
    if not 0 <= overlap < size:
        raise ValueError("Invalid chunk size")
    text = text.strip()
    return [text[i:i+size] for i in range(0, max(len(text)-overlap,1), size-overlap) if text]

def _read(path):
    if path.suffix.lower() == ".pdf":
        return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)
    return path.read_text(encoding="utf-8", errors="ignore")

def index():
    with _index_lock:
        s = get_settings()
        _set_status("indexing", 0)
        files = sorted(p for p in s.knowledge_dir.rglob("*") if p.is_file() and not p.is_symlink() and p.suffix.lower() in {".md", ".txt", ".pdf"})
        h = hashlib.sha256(s.embed_model.encode())
        for f in files:
            h.update(str(f.relative_to(s.knowledge_dir)).encode() + hashlib.sha256(f.read_bytes()).digest())
        digest = h.hexdigest()
        with db.connect() as con:
            row = con.execute("SELECT value FROM meta WHERE key='kb_local_v2'").fetchone()
            vec = con.execute("SELECT value FROM meta WHERE key='kb_vectors_v2'").fetchone()
            count = con.execute("SELECT count(*) FROM chunks").fetchone()[0]
        if not row or row[0]!=digest:
            items = [(f.name,c) for f in files for c in split(_read(f))]
            with db.connect() as con:
                con.execute("DELETE FROM chunks")
                con.executemany("INSERT INTO chunks(source,text,embedding) VALUES(?,?,NULL)",items)
                con.execute("INSERT OR REPLACE INTO meta VALUES('kb_local_v2',?)",(digest,))
                con.execute("DELETE FROM meta WHERE key='kb_vectors_v2'")
            count = len(items)
            vec = None
        _set_status("local", count)
        if vec and vec[0]==digest:
            _set_status("ready",count)
            return
        try:
            with db.connect() as con:
                rows = con.execute("SELECT id,text FROM chunks ORDER BY id").fetchall()
            vectors = nvidia.embed([r["text"] for r in rows],"passage") if rows else []
            if len(vectors)!=len(rows): raise ValueError("Incomplete embedding response")
            with db.connect() as con:
                con.executemany("UPDATE chunks SET embedding=? WHERE id=?",[(v.tobytes(),r["id"]) for r,v in zip(rows,vectors)])
                con.execute("INSERT OR REPLACE INTO meta VALUES('kb_vectors_v2',?)",(digest,))
            _set_status("ready",count)
            log.info("indexed %d chunks from %d files",count,len(files))
        except Exception as e:
            _set_status("local",count)
            log.warning("Semantic indexing unavailable (%s); %d local chunks retained",type(e).__name__,count)

def nearest(query_vec: np.ndarray, rows: list, k: int) -> list:
    rows = [r for r in rows if r["embedding"] and len(r["embedding"]) == query_vec.size * 4]
    if not rows:
        return []
    matrix = np.stack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])
    return [rows[i] for i in np.argsort(-(matrix @ query_vec))[:k]]

def tokens(text):
    # Preserve Unicode letters and combining marks in Hindi/Marathi.
    return [x for x in re.findall(r"[^\W_]+|[\u0900-\u097f]+",text.casefold(),re.UNICODE) if len(x)>1]

def lexical(query, texts, k):
    q=set(tokens(query))
    if not q: return []
    ranked=[]
    for i,t in enumerate(texts):
        counts=Counter(tokens(t))
        score=sum(min(counts[w],3) for w in q)
        if score: ranked.append((score,i))
    return [texts[i] for _,i in sorted(ranked,key=lambda x:(-x[0],x[1]))[:k]]

def best(query: str, texts: list[str]) -> list[str]:
    k = get_settings().rerank_k
    if len(texts) <= 1: return texts
    try:
        return [texts[i] for i in nvidia.rerank(query, texts)[:k] if 0<=i<len(texts)]
    except Exception:
        log.warning("Rerank unavailable")
        return texts[:k]

def has_vectors():
    with db.connect() as con:
        return bool(con.execute("SELECT 1 FROM chunks WHERE embedding IS NOT NULL LIMIT 1").fetchone())

def query_vector(query):
    global _semantic_retry_at
    if not has_vectors() or time.monotonic() < _semantic_retry_at:
        return None
    try:
        return nvidia.embed([query[:6000]],"query")[0]
    except Exception:
        _semantic_retry_at=time.monotonic()+60
        log.warning("Semantic query unavailable; using local search for 60 seconds")
        return None

def search(query: str, query_vec=None) -> list[str]:
    with db.connect() as con:
        rows=con.execute("SELECT text,embedding FROM chunks").fetchall()
    if query_vec is not None:
        found=nearest(query_vec,rows,get_settings().retrieve_k)
        if found: return best(query,[r["text"] for r in found])
    return lexical(query,[r["text"] for r in rows],get_settings().rerank_k)
