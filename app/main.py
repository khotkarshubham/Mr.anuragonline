import logging, time, uuid, secrets, threading, hmac, hashlib, shutil
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, Query
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from . import chat, db, rag, imports, profile
from .config import ROOT, get_settings

log = logging.getLogger('api')
hits = OrderedDict()
lock = threading.Lock()
active = set()
upload_guard = threading.Lock()

@asynccontextmanager
async def lifespan(_):
    s = get_settings()
    if len(s.access_password) < 16 or len(s.session_secret) < 32 or s.access_password.startswith("replace-with-") or s.session_secret.startswith("replace-with-"):
        raise RuntimeError('Configure ACCESS_PASSWORD (16+ chars) and SESSION_SECRET (32+ chars)')
    if s.production and not s.cookie_secure:
        raise RuntimeError('Production requires COOKIE_SECURE=true')
    db.init()
    def build_index():
        try:
            rag.index()
        except Exception:
            rag._set_status('unavailable', 0)
            log.warning('Knowledge indexing unavailable')
    threading.Thread(target=build_index, name='knowledge-index', daemon=True).start()
    yield

app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount('/assets', StaticFiles(directory=ROOT/'static'), name='assets')

@app.middleware('http')
async def security(request, call_next):
    if request.method not in ('GET','HEAD','OPTIONS'):
        origin = request.headers.get('origin')
        if origin != get_settings().public_origin:
            return JSONResponse({'detail':'Invalid origin'},403)
        if request.headers.get('sec-fetch-site') == 'cross-site':
            return JSONResponse({'detail':'Invalid origin'},403)
    # Bound actual received bytes, including chunked requests, before multipart parsing.
    if request.method in ('POST','PUT','PATCH'):
        limit = get_settings().max_images * get_settings().max_image_mb * 1024**2 + 65536
        try:
            if int(request.headers.get('content-length','0')) > limit:
                return JSONResponse({'detail':'Request too large'},413)
        except ValueError:
            return JSONResponse({'detail':'Invalid length'},400)
        total = 0
        receive = request._receive
        async def bounded():
            nonlocal total
            msg = await receive()
            total += len(msg.get('body',b''))
            if total > limit:
                raise HTTPException(413,'Request too large')
            return msg
        request._receive = bounded
    response = await call_next(request)
    response.headers.update({'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','Cache-Control':'no-store','Permissions-Policy':'camera=(), microphone=(), geolocation=()','X-Robots-Tag':'noindex, nofollow, noarchive'})
    if get_settings().cookie_secure:
        response.headers['Strict-Transport-Security']='max-age=31536000'
    return response

def throttle(key, limit):
    now=time.monotonic()
    with lock:
        while hits and (len(hits)>=4096 or now-next(iter(hits.values()))[-1]>60):
            hits.popitem(last=False)
        q=hits.setdefault(key,deque())
        while q and now-q[0]>60: q.popleft()
        if len(q)>=limit: raise HTTPException(429,'Try again in a minute')
        q.append(now); hits.move_to_end(key)

def signature(value):
    return hmac.new(get_settings().session_secret.encode(),value.encode(),hashlib.sha256).hexdigest()

def owner(request: Request):
    token=request.cookies.get('session','')
    try:
        expiry, sig=token.split('.',1)
        if not expiry.isascii() or not expiry.isdecimal() or len(expiry)>12 or not sig.isascii() or len(sig)!=64 or int(expiry)<time.time() or not hmac.compare_digest(signature(expiry),sig): raise ValueError()
    except ValueError:
        raise HTTPException(401,'Sign in required')
    return 'personal-owner'

@app.post('/api/login')
def login(request: Request, response: Response, password: str=Form(...)):
    throttle('login:'+request.client.host,5)
    throttle('login:global',30)
    if not hmac.compare_digest(password.encode(),get_settings().access_password.encode()):
        raise HTTPException(401,'Invalid password')
    expiry=str(int(time.time())+43200)
    response.set_cookie('session',expiry+'.'+signature(expiry),max_age=43200,httponly=True,secure=get_settings().cookie_secure,samesite='strict')
    return {'ok':True}

@app.post('/api/logout')
def logout(response: Response):
    response.delete_cookie('session'); return {'ok':True}

@app.get('/')
def home(): return FileResponse(ROOT/'static'/'index.html')

@app.get('/health')
def health(): return {'status':'ok'}

@app.get('/robots.txt')
def robots(): return Response('User-agent: *\nDisallow: /\n', media_type='text/plain')

@app.get('/favicon.ico')
def favicon(): return FileResponse(ROOT/'static'/'favicon.svg', media_type='image/svg+xml')

@app.get('/api/status')
def index_status(uid:str=Depends(owner)): return rag.status()

def owned(cid,uid):
    with db.connect() as con:
        if not con.execute('SELECT 1 FROM chats WHERE id=? AND owner=?',(cid,uid)).fetchone(): raise HTTPException(404,'Chat not found')

@app.get('/api/chats')
def list_chats(uid: str=Depends(owner)):
    with db.connect() as con: return [dict(r) for r in con.execute('SELECT id,title FROM chats WHERE owner=? ORDER BY updated DESC',(uid,))]

@app.post('/api/chats')
def new_chat(uid: str=Depends(owner), title: str=Form('')):
    throttle('create:'+uid,15)
    cid=uuid.uuid4().hex
    title=title.strip()
    if len(title)>80: raise HTTPException(400,'Chat name must be 80 characters or fewer')
    with db.connect() as con: con.execute('INSERT INTO chats(id,owner,title,custom_title) VALUES(?,?,?,?)',(cid,uid,title or 'New chat',int(bool(title))))
    return {'id':cid, 'title':title or 'New chat'}

@app.patch('/api/chats/{cid}')
def rename(cid:str, title:str=Form(...), uid:str=Depends(owner)):
    title=title.strip()
    if not title or len(title)>80: raise HTTPException(400,'Enter a chat name of 1–80 characters')
    with db.connect() as con:
        result=con.execute('UPDATE chats SET title=?, custom_title=1 WHERE id=? AND owner=?',(title,cid,uid))
        if not result.rowcount: raise HTTPException(404,'Chat not found')
    return {'id':cid,'title':title}

@app.get('/api/chats/{cid}/profile')
def get_profile(cid:str,uid:str=Depends(owner)):
    owned(cid,uid)
    return profile.load(cid)

@app.put('/api/chats/{cid}/profile')
def put_profile(cid:str,value:profile.CoachingProfile,uid:str=Depends(owner)):
    throttle('profile:'+uid,30)
    if not profile.save(cid,uid,value):
        raise HTTPException(404,'Chat not found')
    return value

def _stage():
    path=get_settings().db_path.parent / "import-staging"
    path.mkdir(mode=0o700,exist_ok=True)
    return path

def _cleanup_uploads():
    folder=_stage()
    with db.connect() as con:
        con.execute("DELETE FROM import_uploads WHERE touched<?",(time.time()-86400,))
        live={r["id"] for r in con.execute("SELECT id FROM import_uploads")}
    for path in folder.glob("*.part"):
        if path.stem not in live:
            path.unlink(missing_ok=True)

def _upload(cid, upload_id, uid):
    owned(cid,uid)
    with db.connect() as con:
        row=con.execute("SELECT * FROM import_uploads WHERE id=? AND chat_id=?",(upload_id,cid)).fetchone()
    if not row: raise HTTPException(404,"Upload not found or expired")
    return row

def _finish_export(cid,name,file,import_id,uid):
    with lock:
        if cid in active or len(active)>=2: raise HTTPException(409,"Another operation is in progress")
        owned(cid,uid)
        active.add(cid)
    try:
        return imports.store_export(cid,name,file,import_id)
    except ValueError as e:
        raise HTTPException(400,str(e)) from None
    finally:
        with lock: active.discard(cid)

@app.post('/api/chats/{cid}/imports')
def import_chat(cid:str, file:UploadFile=File(...), uid:str=Depends(owner)):
    owned(cid,uid)
    throttle('import:'+uid,15)
    file.file.seek(0,2)
    size=file.file.tell()
    file.file.seek(0)
    if size>imports.MAX_BYTES: raise HTTPException(413,'Use the chunked import endpoint for large files')
    return _finish_export(cid,file.filename or '',file.file,uuid.uuid4().hex,uid)

@app.post('/api/chats/{cid}/uploads')
def upload_start(cid:str, filename:str=Form(...), size:int=Form(...), uid:str=Depends(owner)):
    owned(cid,uid)
    throttle('import:'+uid,15)
    try: name=imports.filename_for(filename)
    except ValueError as e: raise HTTPException(400,str(e)) from None
    limit=get_settings().max_import_mb*1024**2
    if size<=0: raise HTTPException(400,'Select a nonempty chat export')
    if size>limit: raise HTTPException(413,f'File exceeds the server storage safety limit ({get_settings().max_import_mb} MB). Administrator can raise MAX_IMPORT_MB.')
    with upload_guard:
        _cleanup_uploads()
        with db.connect() as con:
            reserved,n=con.execute("SELECT coalesce(sum(size),0),count(*) FROM import_uploads").fetchone()
            if n>=4: raise HTTPException(429,'Too many unfinished uploads. Cancel one or try later.')
            if shutil.disk_usage(_stage()).free<(reserved+size)*3+64*1024**2:
                raise HTTPException(507,'Not enough free disk space for import. Increase EC2 storage.')
            upload_id=uuid.uuid4().hex
            con.execute("INSERT INTO import_uploads VALUES(?,?,?,?,?)",(upload_id,cid,name,size,time.time()))
        (_stage()/f"{upload_id}.part").touch(mode=0o600)
    return {"id":upload_id,"chunk_bytes":imports.CHUNK_BYTES}

@app.post('/api/chats/{cid}/uploads/{upload_id}/chunk')
def upload_chunk(cid:str,upload_id:str,offset:int=Form(...),file:UploadFile=File(...),uid:str=Depends(owner)):
    raw=file.file.read(imports.CHUNK_BYTES+1)
    if not raw or len(raw)>imports.CHUNK_BYTES: raise HTTPException(413,'Invalid upload chunk size')
    with upload_guard:
        row=_upload(cid,upload_id,uid)
        path=_stage()/f"{row['id']}.part"
        if not path.exists(): raise HTTPException(409,'Upload interrupted; start again')
        current=path.stat().st_size
        if offset<0 or offset+len(raw)>row["size"]: raise HTTPException(400,'Invalid chunk offset')
        with path.open('r+b') as target:
            if offset<current and offset+len(raw)<=current:
                target.seek(offset)
                if target.read(len(raw))!=raw: raise HTTPException(409,'Chunk does not match uploaded bytes')
            elif offset==current:
                if shutil.disk_usage(path.parent).free<len(raw)+32*1024**2:
                    raise HTTPException(507,'Server disk is full')
                target.seek(current)
                try: target.write(raw); target.flush()
                except OSError:
                    target.truncate(current)
                    raise HTTPException(507,'Upload storage unavailable') from None
                current+=len(raw)
            else: raise HTTPException(409,'Unexpected upload offset')
        with db.connect() as con: con.execute("UPDATE import_uploads SET touched=? WHERE id=?",(time.time(),upload_id))
    return {"received":current}

@app.post('/api/chats/{cid}/uploads/{upload_id}/finish')
def upload_finish(cid:str,upload_id:str,uid:str=Depends(owner)):
    owned(cid,uid)
    with upload_guard:
        with db.connect() as con:
            final=con.execute("SELECT id AS import_id,filename,characters,segments FROM chat_imports WHERE id=? AND chat_id=?",(upload_id,cid)).fetchone()
        if final: return dict(final)
        row=_upload(cid,upload_id,uid)
        path=_stage()/f"{row['id']}.part"
        if not path.exists() or path.stat().st_size!=row["size"]: raise HTTPException(409,'Upload is not complete')
        with path.open('rb') as file:
            result=_finish_export(cid,row["filename"],file,upload_id,uid)
        with db.connect() as con: con.execute("DELETE FROM import_uploads WHERE id=?",(upload_id,))
        path.unlink(missing_ok=True)
        return result

@app.delete('/api/chats/{cid}/uploads/{upload_id}',status_code=204)
def upload_cancel(cid:str,upload_id:str,uid:str=Depends(owner)):
    with upload_guard:
        row=_upload(cid,upload_id,uid)
        with db.connect() as con: con.execute("DELETE FROM import_uploads WHERE id=?",(upload_id,))
        (_stage()/f"{row['id']}.part").unlink(missing_ok=True)
    return Response(status_code=204)

@app.get('/api/chats/{cid}/imports/{import_id}/segments')
def read_import(cid:str,import_id:str,after:int=Query(-1,ge=-1),uid:str=Depends(owner)):
    owned(cid,uid)
    with db.connect() as con:
        info=con.execute("SELECT filename,characters,segments FROM chat_imports WHERE id=? AND chat_id=?",(import_id,cid)).fetchone()
        if not info: raise HTTPException(404,'Import not found')
        rows=con.execute("SELECT seq,text FROM import_segments WHERE import_id=? AND chat_id=? AND seq>? ORDER BY seq LIMIT 8",(import_id,cid,after)).fetchall()
    return {**dict(info),"parts":[dict(r) for r in rows],"next":rows[-1]["seq"] if rows and rows[-1]["seq"]+1<info["segments"] else None}

@app.get('/api/chats/{cid}/messages')
def history(cid:str,uid:str=Depends(owner)):
    owned(cid,uid)
    with db.connect() as con:
        rows=con.execute('SELECT role,content,context FROM messages WHERE chat_id=? ORDER BY id',(cid,)).fetchall()
    return [{"role":r["role"],"content":r["content"],**({"import_id":r["context"]} if r["role"]=="import" and r["context"] else {})} for r in rows]

@app.delete('/api/chats/{cid}',status_code=204)
def delete_chat(cid:str,uid:str=Depends(owner)):
    with upload_guard:
        with lock:
            if cid in active: raise HTTPException(409,'Reply in progress')
            owned(cid,uid)
            with db.connect() as con: con.execute('DELETE FROM chats WHERE id=?',(cid,))
        _cleanup_uploads()
    return Response(status_code=204)

@app.post('/api/chats/{cid}/messages')
def send(cid:str,request:Request,text:str=Form(''),images:list[UploadFile]=File(default=[]),uid:str=Depends(owner)):
    s=get_settings(); owned(cid,uid); throttle('send:'+uid,s.requests_per_minute)
    text=text.strip()
    if len(text)>s.max_text_chars or len(images)>s.max_images or not(text or images): raise HTTPException(400,'Invalid message size')
    urls=[]
    for f in images:
        raw=f.file.read(s.max_image_mb*1024**2+1)
        if len(raw)>s.max_image_mb*1024**2: raise HTTPException(413,'Image too large')
        try: urls.append(chat.to_data_url(raw))
        except Exception: raise HTTPException(400,'Invalid image')
    def body():
        with lock:
            if cid in active or len(active)>=2:
                yield_error=True
            else:
                active.add(cid); yield_error=False
        if yield_error:
            yield '\n[Another reply is in progress.]'; return
        try:
            owned(cid,uid)
            yield from chat.reply(cid,text or 'Help me reply to this.',urls)
        except Exception as e:
            log.warning('Reply failed: %s',type(e).__name__)
            yield '\n[AI reply unavailable or incomplete. Please retry; no completed reply was saved.]'
        finally:
            with lock: active.discard(cid)
    return StreamingResponse(body(),media_type='text/plain; charset=utf-8',headers={'X-Accel-Buffering':'no'})
