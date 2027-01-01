"""Per-chat context, secure editing, and prompt delivery tests (synthetic only)."""
import pytest
from fastapi.testclient import TestClient
from app import main, db, rag, nvidia, profile, chat
from app.config import get_settings

ORIGIN={"Origin":"http://testserver"}

@pytest.fixture
def client(monkeypatch,tmp_path):
    for key,val in {"NVIDIA_API_KEY":"test","ACCESS_PASSWORD":"a-test-password-1234","SESSION_SECRET":"s"*64,
                    "DB_PATH":str(tmp_path/"profile.db"),"PUBLIC_ORIGIN":"http://testserver"}.items():
        monkeypatch.setenv(key,val)
    get_settings.cache_clear(); main.hits.clear()
    monkeypatch.setattr(rag,"index",lambda:None)
    with TestClient(main.app) as c:
        yield c
    get_settings.cache_clear()

def login(c):
    assert c.post("/api/login",headers=ORIGIN,data={"password":"a-test-password-1234"}).status_code==200

def create(c):
    return c.post("/api/chats",headers=ORIGIN).json()["id"]

def test_profile_scope_validation_and_delete(client):
    assert client.get("/api/chats/missing/profile").status_code==401
    login(client)
    cid, other=create(client),create(client)
    url=f"/api/chats/{cid}/profile"
    assert client.get(url).json()==profile.CoachingProfile().model_dump()
    value={"me":"Sample sender","recipient":"Sample recipient","stage":"friendship","style":"playful",
           "language":"Hinglish","goal":"continue banter","format":"reply only","notes":"Keep it casual"}
    assert client.put(url,json=value).status_code==403
    assert client.put(url,headers=ORIGIN,json={"style":"invalid"}).status_code==422
    assert client.put(url,headers=ORIGIN,json={"notes":"x"*2001}).status_code==422
    assert client.put(url,headers=ORIGIN,json={"unexpected":"field"}).status_code==422
    assert client.put(url,headers=ORIGIN,json=value).json()==value
    assert client.get(url).json()==value
    assert client.get(f"/api/chats/{other}/profile").json()==profile.CoachingProfile().model_dump()
    assert client.get("/api/chats/missing/profile").status_code==404
    assert client.put("/api/chats/missing/profile",headers=ORIGIN,json=value).status_code==404
    assert client.put(url,headers=ORIGIN,json={}).json()==profile.CoachingProfile().model_dump()
    assert client.delete(f"/api/chats/{cid}",headers=ORIGIN).status_code==204
    with db.connect() as con:
        assert con.execute("SELECT count(*) FROM chat_profiles WHERE chat_id=?",(cid,)).fetchone()[0]==0

def test_context_reaches_both_model_stages(client,monkeypatch):
    login(client)
    cid=create(client)
    value={"me":"Sample sender","recipient":"Sample recipient","stage":"talking stage","style":"calm",
           "language":"Marathi","goal":"understand tone","format":"deeper analysis","notes":"No invitation for now"}
    assert client.put(f"/api/chats/{cid}/profile",headers=ORIGIN,json=value).status_code==200
    seen=[]
    def check(messages):
        prefs=[m for m in messages if m["content"].startswith("User-saved coaching preferences")]
        assert len(prefs)==1 and prefs[0]["role"]=="user"
        assert "No invitation for now" in prefs[0]["content"]
        assert "Marathi" in prefs[0]["content"] and "Sample recipient" in prefs[0]["content"]
        assert "Current request overrides preferences" in prefs[0]["content"]
        assert messages[-1]["content"]=="Only give a short reply today"
    def complete(messages,*args,**kwargs):
        check(messages);seen.append("assessment");return "No recipient message yet"
    def stream(messages):
        check(messages);seen.append("draft");yield "Share their last message."
    monkeypatch.setattr(nvidia,"complete",complete)
    monkeypatch.setattr(nvidia,"stream",stream)
    assert client.post(f"/api/chats/{cid}/messages",headers=ORIGIN,data={"text":"Only give a short reply today"}).text=="Share their last message."
    assert seen==["assessment","draft"]

def test_default_profile_does_not_add_empty_prompt(client):
    login(client)
    cid=create(client)
    assert profile.prompt(profile.load(cid))==""
    with db.connect() as con:
        assert not profile.save(cid,"different-owner",profile.CoachingProfile(style="calm"))
