"""Regression tests for the gap between summarized and recent messages."""
import pytest
from app import chat, db, nvidia
from app.config import get_settings

@pytest.fixture
def memory(monkeypatch, tmp_path):
    monkeypatch.setenv("NVIDIA_API_KEY", "test")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("TONE_ANALYSIS_ENABLED", "false")  # routing covered in test_tone.py
    get_settings.cache_clear()
    db.init()
    with db.connect() as con:
        con.execute("INSERT INTO chats(id,owner,title) VALUES('c','owner','test')")
    def seed(n, extra=""):
        with db.connect() as con:
            con.executemany("INSERT INTO messages(chat_id,role,content) VALUES('c',?,?)",
                            [("user" if i%2==0 else "assistant", f"turn-{i} "+extra) for i in range(n)])
    def unavailable(*args):
        raise RuntimeError("mock retrieval unavailable")
    monkeypatch.setattr(nvidia, "embed", unavailable)
    yield seed
    get_settings.cache_clear()

def capture(monkeypatch):
    seen=[]
    def stream(messages):
        seen.extend(messages)
        yield "reply"
    monkeypatch.setattr(nvidia, "stream", stream)
    assert "".join(chat.reply("c", "next message", []))=="reply"
    return seen

def test_all_unsummarized_recent_messages_reach_model(memory, monkeypatch):
    memory(19)
    def should_not_compact(*args):
        pytest.fail("unexpected summary call")
    monkeypatch.setattr(nvidia,"complete",should_not_compact)
    seen=capture(monkeypatch)
    assert [m["content"].strip() for m in seen[1:-1]]==[f"turn-{i}" for i in range(19)]

def test_compaction_keeps_summary_and_recent(memory, monkeypatch):
    memory(20)
    monkeypatch.setattr(nvidia,"complete",lambda messages:"memory of turns 0–7")
    seen=capture(monkeypatch)
    assert "memory of turns 0–7" in seen[0]["content"]
    assert [m["content"].strip() for m in seen[1:-1]]==[f"turn-{i}" for i in range(8,20)]
    with db.connect() as con:
        assert con.execute("SELECT summarized_upto FROM chats").fetchone()[0]==8

def test_character_threshold_remains_active(memory, monkeypatch):
    memory(14, "x"*1800)
    monkeypatch.setattr(nvidia,"complete",lambda messages:"compacted")
    seen=capture(monkeypatch)
    assert "compacted" in seen[0]["content"]
    assert len(seen[1:-1])==12

def test_failed_summary_does_not_advance_cursor(memory, monkeypatch):
    memory(20)
    monkeypatch.setattr(nvidia,"complete",lambda messages:"")
    seen=capture(monkeypatch)
    assert len(seen[1:-1])==20
    with db.connect() as con:
        assert con.execute("SELECT summarized_upto FROM chats").fetchone()[0]==0

def test_failed_summary_bounds_context(memory, monkeypatch):
    memory(30)
    monkeypatch.setattr(nvidia,"complete",lambda messages:"")
    seen=capture(monkeypatch)
    assert len(seen[1:-1])==24
    assert seen[1]["content"].strip()=="turn-6"
