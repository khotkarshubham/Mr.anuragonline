import io
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from app import main, chat, rag
from app.config import get_settings

@pytest.fixture
def client(monkeypatch,tmp_path):
    for k,v in {'NVIDIA_API_KEY':'test','ACCESS_PASSWORD':'a-long-test-password','SESSION_SECRET':'x'*64,'DB_PATH':str(tmp_path/'test.db'),'PUBLIC_ORIGIN':'http://testserver'}.items(): monkeypatch.setenv(k,v)
    monkeypatch.setenv("TONE_ANALYSIS_ENABLED", "false")  # routing covered in test_tone.py
    get_settings.cache_clear(); main.hits.clear(); monkeypatch.setattr(rag,'index',lambda:None)
    with TestClient(main.app) as c: yield c
    get_settings.cache_clear()

def test_auth_and_origin(client):
    assert client.get('/api/chats').status_code==401
    assert client.post('/api/login',data={'password':'a-long-test-password'}).status_code==403
    h={'Origin':'http://testserver'}
    assert client.post('/api/login',data={'password':'wrong'},headers=h).status_code==401
    assert client.post('/api/login',data={'password':'a-long-test-password'},headers=h).status_code==200
    assert client.get('/api/chats').status_code==200
    cid=client.post('/api/chats',headers=h).json()['id']
    assert client.delete('/api/chats/'+cid,headers=h).status_code==204
    assert client.get('/api/chats/'+cid+'/messages').status_code==404
    assert client.post('/api/logout',headers=h).status_code==200
    assert client.get('/api/chats').status_code==401

def test_headers(client):
    assert "script-src 'self'" in client.get('/').headers['content-security-policy']
    assert client.get('/').headers['cache-control']=='no-store'

def test_image():
    with pytest.raises(Exception): chat.to_data_url(b'not image')
    b=io.BytesIO(); Image.new('RGB',(10,10)).save(b,format='PNG')
    assert chat.to_data_url(b.getvalue()).startswith('data:image/jpeg;base64,')

def test_forged_session_rejected(client):
    client.cookies.set('session','9999999999.invalid-signature')
    assert client.get('/api/chats').status_code==401

def test_stream_and_history_when_embeddings_unavailable(client, monkeypatch):
    from app import nvidia
    def unavailable(*args, **kwargs):
        raise RuntimeError('mock retrieval failure')
    monkeypatch.setattr(nvidia,'embed',unavailable)
    monkeypatch.setattr(nvidia,'stream',lambda messages: iter(['Hello ', 'there!']))
    h={'Origin':'http://testserver'}
    assert client.post('/api/login',data={'password':'a-long-test-password'},headers=h).status_code==200
    cid=client.post('/api/chats',headers=h).json()['id']
    response=client.post(f'/api/chats/{cid}/messages',data={'text':'Hi'},headers=h)
    assert response.status_code==200 and response.text=='Hello there!'
    assert client.get(f'/api/chats/{cid}/messages').json()==[
        {'role':'user','content':'Hi'},{'role':'assistant','content':'Hello there!'}]

def test_oversized_request_rejected(client):
    h={'Origin':'http://testserver','Content-Length':str(40*1024**2)}
    assert client.post('/api/login',data={'password':'x'},headers=h).status_code==413

def test_oversized_image_dimensions():
    from PIL import Image
    # Tiny compressed image with excessively large decoded dimensions.
    b=io.BytesIO(); Image.new('1',(5000,5000)).save(b,format='PNG')
    with pytest.raises(ValueError):
        chat.to_data_url(b.getvalue())
