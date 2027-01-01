import threading
import time
import httpx
from fastapi.testclient import TestClient
from app import db, main, nvidia, rag
from app.config import get_settings

def setup(monkeypatch,tmp_path):
    for k,v in {"NVIDIA_API_KEY":"test","ACCESS_PASSWORD":"a-long-test-password","SESSION_SECRET":"x"*64,"DB_PATH":str(tmp_path/"test.db"),"PUBLIC_ORIGIN":"http://testserver","CHAT_MODEL":"primary","FALLBACK_MODEL":"fallback"}.items():
        monkeypatch.setenv(k,v)
    get_settings.cache_clear()

def test_background_index_does_not_block_startup(monkeypatch,tmp_path):
    setup(monkeypatch,tmp_path)
    started=threading.Event(); release=threading.Event(); finished=threading.Event()
    def index():
        started.set();release.wait(3);finished.set()
    monkeypatch.setattr(rag,"index",index)
    try:
        with TestClient(main.app) as c:
            assert started.wait(1)
            assert not finished.is_set()
            assert c.get("/health").json()=={"status":"ok"}
            release.set()
            assert finished.wait(1)
    finally:
        release.set();get_settings.cache_clear()

def test_local_fallback_when_embedding_unavailable(monkeypatch,tmp_path):
    setup(monkeypatch,tmp_path)
    folder=tmp_path/"knowledge";folder.mkdir()
    (folder/"one.md").write_text("Respect boundaries and consent")
    (folder/"two.md").write_text("Profile photos and hobbies")
    monkeypatch.setenv("KNOWLEDGE_DIR",str(folder))
    get_settings.cache_clear(); db.init()
    def fail(*args): raise RuntimeError("503")
    monkeypatch.setattr(nvidia,"embed",fail)
    try:
        rag.index()
        assert rag.status()["knowledge"]=="local"
        assert rag.search("boundaries")==["Respect boundaries and consent"]
        assert not rag.has_vectors()
    finally: get_settings.cache_clear()

def test_chat_completion_fallback_on_503(monkeypatch,tmp_path):
    setup(monkeypatch,tmp_path)
    models=[]
    def handler(req):
        import json
        model=json.loads(req.content)["model"]
        models.append(model)
        if model=="primary": return httpx.Response(503,request=req)
        return httpx.Response(200,json={"choices":[{"message":{"content":"fallback success"}}]},request=req)
    monkeypatch.setattr(nvidia,"client",httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        assert nvidia.complete([{"role":"user","content":"Hi"}])=="fallback success"
        assert models==["primary","fallback"]
    finally: get_settings.cache_clear()

def test_stream_fallback_on_503(monkeypatch,tmp_path):
    setup(monkeypatch,tmp_path)
    models=[]
    def handler(req):
        import json
        model=json.loads(req.content)["model"];models.append(model)
        if model=="primary":return httpx.Response(503,request=req)
        return httpx.Response(200,text='data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n',request=req)
    monkeypatch.setattr(nvidia,"client",httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        assert "".join(nvidia.stream([{"role":"user","content":"Hi"}]))=="ok"
        assert models==["primary","fallback"]
    finally:get_settings.cache_clear()

def test_partial_stream_is_not_treated_as_completed(monkeypatch,tmp_path):
    import pytest
    setup(monkeypatch,tmp_path)
    def handler(req):
        return httpx.Response(200,text='data: {"choices":[{"delta":{"content":"partial"}}]}\n\n',request=req)
    monkeypatch.setattr(nvidia,"client",httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        chunks=nvidia.stream([{"role":"user","content":"Hi"}])
        assert next(chunks)=="partial"
        with pytest.raises(ValueError): next(chunks)
    finally:get_settings.cache_clear()

def test_analysis_model_budget_and_primary_fallback(monkeypatch,tmp_path):
    import json
    setup(monkeypatch,tmp_path)
    seen=[]
    def handler(req):
        body=json.loads(req.content)
        seen.append((body["model"],body["max_tokens"]))
        if body["model"]=="analysis":
            return httpx.Response(503,request=req)
        return httpx.Response(200,json={"choices":[{"message":{"content":"assessment"},"finish_reason":"stop"}]},request=req)
    monkeypatch.setattr(nvidia,"client",httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        assert nvidia.complete([{"role":"user","content":"Assess"}],"analysis",max_tokens=4096)=="assessment"
        assert seen==[("analysis",4096),("primary",4096)]
    finally:get_settings.cache_clear()
