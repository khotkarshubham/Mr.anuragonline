from pathlib import Path

import numpy as np
from app import db, nvidia, rag
from app.config import get_settings

def test_curated_knowledge_index(monkeypatch, tmp_path):
    monkeypatch.setenv("NVIDIA_API_KEY", "test")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "kb.db"))
    # Test only bundled Markdown, never a deployment’s private documents.
    source = Path(__file__).resolve().parents[1] / "knowledge"
    target = tmp_path / "knowledge"
    for path in source.rglob("*.md"):
        if "private" in path.relative_to(source).parts:
            continue
        dst = target / path.relative_to(source)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(path.read_bytes())
    monkeypatch.setenv("KNOWLEDGE_DIR", str(target))
    get_settings.cache_clear()
    db.init()
    calls = []
    def embed(texts, input_type):
        calls.append((texts, input_type))
        return [np.array([1., 0.], dtype=np.float32) for _ in texts]
    monkeypatch.setattr(nvidia, "embed", embed)
    try:
        rag.index()
        with db.connect() as con:
            rows = con.execute("SELECT source,text FROM chunks").fetchall()
        names = {r["source"] for r in rows}
        expected = {p.name for p in get_settings().knowledge_dir.rglob("*.md")}
        assert expected <= names
        assert len(expected) >= 13
        assert all(len(r["text"]) <= 1200 for r in rows)
        assert all(not r["source"].lower().endswith(".pdf") for r in rows)
        assert calls and calls[0][1] == "passage"
        rag.index()
        assert len(calls) == 1  # no re-embedding unchanged knowledge
    finally:
        get_settings.cache_clear()
