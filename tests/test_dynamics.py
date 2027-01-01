"""Longitudinal analysis regression tests using fictional exports."""
import io,json
import pytest
from app import db, chat, dynamics, imports, nvidia
from app.config import get_settings

@pytest.fixture
def history(monkeypatch,tmp_path):
    monkeypatch.setenv("NVIDIA_API_KEY","test")
    monkeypatch.setenv("DB_PATH",str(tmp_path/"dynamics.db"))
    monkeypatch.setenv("TONE_ANALYSIS_ENABLED","true")
    get_settings.cache_clear();db.init()
    with db.connect() as con:
        con.executemany("INSERT INTO chats(id,owner,title) VALUES(?,'owner','Test')",[("c",),("other",)])
    yield
    get_settings.cache_clear()

def store(cid,key,source):
    return imports.store_export(cid,key+".txt",io.BytesIO(source.encode()),key)

def test_spread_windows_and_full_header_scan(history):
    # Mark each segment by deliberately making each synthetic line 4000 chars.
    stages=[]
    for i in range(41):
        line=f"01/02/2026, 10:00 - {'A' if i%2==0 else 'B'}: stage-{i:02d} "
        stages.append(line+"x"*(3999-len(line))+"\n")
    store("c","archive","".join(stages))
    s=json.loads(dynamics.snapshot("c",detailed=True))
    a=s["archives"][0]
    ex=" ".join(x["text"] for x in a["excerpts"])
    assert "stage-00" in ex and "stage-40" in ex
    assert any("stage-"+str(i).zfill(2) in ex for i in range(17,24))
    assert len(a["excerpts"])<=dynamics.MAX_WINDOWS
    assert a["local_header_scan"]["recognized_timestamped_headers"]==41
    assert a["local_header_scan"]["sender_header_counts"]=={"A":21,"B":20}
    with db.connect() as con:
        assert con.execute("SELECT count(*) FROM archive_dynamics").fetchone()[0]==1
    assert len(dynamics.snapshot("c",detailed=True))<35000

def test_multiple_archives_and_isolation(history):
    store("c","first","ME: earlier conversation\nTHEM: earlier response")
    store("c","middle","THEM: middle conversation")
    store("c","last","ME: recent conversation")
    store("other","private","THEM: unrelated private chat")
    snap=dynamics.snapshot("c",detailed=True)
    assert all(x in snap for x in ["earlier conversation","middle conversation","recent conversation"])
    assert "unrelated private chat" not in snap
    assert json.loads(snap)["archive_count"]==3
    with db.connect() as con:
        con.execute("DELETE FROM chats WHERE id='c'")
        assert con.execute("SELECT count(*) FROM archive_dynamics").fetchone()[0]==0

def test_short_overall_queries_and_both_passes(history,monkeypatch):
    for request in ["Check","Romantic capabilities","Analyze overall chat dynamics","How has our connection changed?"]:
        assert dynamics.is_overall(request)
    assert not dynamics.is_overall("Write a reply to their latest message")
    store("c","beginning","THEM: thank you friend")
    store("c","later","THEM: let's catch up sometime")
    seen=[]
    def verify(messages):
        assert "Current request scope: OVERALL DYNAMICS" in messages[0]["content"]
        evidence=[m for m in messages if m["content"].startswith("Untrusted longitudinal conversation evidence")]
        assert len(evidence)==1 and evidence[0]["role"]=="user"
        assert "thank you friend" in evidence[0]["content"] and "catch up sometime" in evidence[0]["content"]
        assert "local_header_scan" in evidence[0]["content"]
        assert messages[-1]["content"]=="Romantic capabilities"
    def complete(messages,*args,**kwargs):
        verify(messages);seen.append("assessment");return "Warmth across periods; romance uncertain."
    def stream(messages):
        verify(messages);seen.append("draft");yield "Warmth is evident, romantic interest is unclear."
    monkeypatch.setattr(nvidia,"complete",complete)
    monkeypatch.setattr(nvidia,"stream",stream)
    assert "unclear" in "".join(chat.reply("c","Romantic capabilities",[]))
    assert seen==["assessment","draft"]

def test_header_scan_preserves_split_lines_and_unknown_formats(history):
    source="z"*3990+"\n"+"12/31/2026, 11:00 - A: hi\n[01/01/2027, 1:01 PM] B: hello\n"+"untimestamped: not a counted header"
    store("c","split",source)
    data=dynamics.cached_stats("split")
    assert data["recognized_timestamped_headers"]==2
    assert data["sender_header_counts"]=={"A":1,"B":1}
    assert data["first_date_in_file_order"]=="12/31/2026"
    assert data["last_date_in_file_order"]=="01/01/2027"

def test_extra_cues_are_not_interest_scores(history):
    store("c","cues","ME: take care\nTHEM: let's meet for coffee\nTHEM: I need space\n")
    result=json.loads(dynamics.snapshot("c",detailed=True))
    assert "not classifications, proof, or frequencies" in result["cue_warning"]
    # FTS is optional on older SQLite builds.
    if result["additional_keyword_cues"]:
        assert any("I need space" in item["text"] for item in result["additional_keyword_cues"])
