"""Offline regression tests for grounded tone assessment and drafting.
Synthetic exchanges only; no production or user transcripts.
"""
import io
import pytest
from app import chat, db, imports, nvidia
from app.config import get_settings

@pytest.fixture
def conversation(monkeypatch,tmp_path):
    monkeypatch.setenv("NVIDIA_API_KEY","test")
    monkeypatch.setenv("DB_PATH",str(tmp_path/"tone.db"))
    monkeypatch.setenv("ANALYSIS_MODEL","test-analysis-model")
    monkeypatch.setenv("TONE_ANALYSIS_ENABLED","true")
    get_settings.cache_clear()
    db.init()
    with db.connect() as con:
        con.execute("INSERT INTO chats(id,owner,title) VALUES('sample','owner','Friend')")
    yield
    get_settings.cache_clear()

def test_assessment_then_draft_uses_import_and_current_request(conversation, monkeypatch):
    data=("ME: You still owe me chai 😂\nTHEM: haha okay, after my exam!\n"
          "ME: all the best then\nTHEM: thanks, I'll text you later\n")
    imports.store_export("sample","chat.txt",io.BytesIO(data.encode()),"archive")
    calls=[]
    def complete(messages,model=None,*,max_tokens=None):
        calls.append(("assess",messages))
        assert model=="test-analysis-model" and max_tokens==4096
        assert "brief factual conversation assessment" in messages[0]["content"]
        assert "after my exam" in "".join(m["content"] for m in messages)
        assert messages[-1]["content"]=="Help me reply"
        return "Evidence: exam and a promise to text later. Tone: friendly; not proof of attraction. Next move: give space."
    def stream(messages):
        calls.append(("draft",messages))
        assert messages[-1]["content"]=="Help me reply"
        assert "Untrusted preliminary tone assessment" in messages[-2]["content"]
        assert "not proof of attraction" in messages[-2]["content"]
        assert "brief factual conversation assessment" not in messages[0]["content"]
        yield "Let them focus on the exam.\n\nReply:\nAll the best, baad mein baat karte h"
    monkeypatch.setattr(nvidia,"complete",complete)
    monkeypatch.setattr(nvidia,"stream",stream)
    assert "Reply:" in "".join(chat.reply("sample","Help me reply",[]))
    assert [c[0] for c in calls]==["assess","draft"]
    with db.connect() as con:
        rows=con.execute("SELECT role,content FROM messages WHERE chat_id='sample' AND role!='import' ORDER BY id").fetchall()
    assert len(rows)==2
    assert "preliminary tone assessment" not in rows[1]["content"]

def test_assessment_failure_still_drafts(conversation,monkeypatch):
    def fail(*args,**kwargs):
        raise RuntimeError("offline")
    monkeypatch.setattr(nvidia,"complete",fail)
    def stream(messages):
        assert "actual exchange" in messages[0]["content"]
        assert "preliminary tone assessment" not in "".join(m["content"] for m in messages)
        yield "Could you share their last message?"
    monkeypatch.setattr(nvidia,"stream",stream)
    assert "last message" in "".join(chat.reply("sample","Help me respond",[]))

def test_newest_first_and_screenshot_context_used(conversation,monkeypatch):
    data="2027-01-01 THEM: not today please\n"+("2026-12-01 ME: old chat\n"*700)
    imports.store_export("sample","export.txt",io.BytesIO(data.encode()),"archive")
    def complete(messages, model=None, *, max_tokens=None):
        all_text="".join(m["content"] for m in messages)
        assert "not today please" in all_text and "reverse-sorted" in all_text
        assert "THEM: need a break" in all_text
        return "Evidence: explicit request for time. Next move: respect it."
    monkeypatch.setattr(chat,"read_screenshots",lambda urls:"THEM: need a break")
    monkeypatch.setattr(nvidia,"complete",complete)
    monkeypatch.setattr(nvidia,"stream",lambda messages:iter(["Give them space."]))
    assert "".join(chat.reply("sample","What now?",["test-image"]))=="Give them space."

def test_screenshot_transcription_keeps_sender_and_last_message(conversation,monkeypatch):
    def complete(messages,model):
        prompt=messages[0]["content"][0]["text"]
        assert "preserve its internal sender labels" in prompt
        return "ME: first\n"+("x"*9000)+"\nTHEM: last important message"
    monkeypatch.setattr(nvidia,"complete",complete)
    result=chat.read_screenshots(["test-image"])
    assert "ME: first" in result and "THEM: last important message" in result
    assert len(result)<8100

def test_instructions_require_evidence_and_one_draft(conversation):
    instructions=get_settings().instructions_file.read_text()
    assert 'one best copy-ready reply' in instructions
    assert 'Do not assert' in instructions
    assert 'A single short or slow reply is not proof of disinterest' in instructions
