"""Streaming, inert chat exports and bounded retrieval from local SQLite."""
import io
import re
import json
import sqlite3
from html.parser import HTMLParser
from pathlib import Path
import ijson
from . import db
from .config import get_settings

# Direct endpoint remains for older clients. New clients upload any supported
# file in 1 MiB requests, up to the configured file/disk safety limit.
MAX_BYTES = 8 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024
SEGMENT_CHARS = 4000
PREVIEW_CHARS = 12000
SUFFIXES = {".txt", ".json", ".html", ".htm"}
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

class TranscriptHTML(HTMLParser):
    BLOCKS = {"p", "div", "section", "article", "li", "tr", "td", "br", "h1", "h2", "h3", "blockquote"}
    SKIP = {"script", "style", "head", "template", "iframe", "object", "svg", "noscript"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = []
    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip.append(tag)
        elif not self.skip and tag in self.BLOCKS:
            self.parts.append("\n")
    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
        elif tag in self.BLOCKS:
            self.parts.append("\n")
    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)
    def drain(self):
        result = "".join(self.parts)
        self.parts.clear()
        return result

def filename_for(name):
    name = (name or "").replace("\\", "/").split("/")[-1]
    if Path(name).suffix.lower() not in SUFFIXES:
        raise ValueError("Use TXT, JSON or HTML chat exports")
    # Preserve the extension even for long filenames.
    suffix = Path(name).suffix
    return name[:100-len(suffix)] + suffix if len(name)>100 else name

def _text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(x if isinstance(x, str) else x.get("text", "") if isinstance(x, dict) and isinstance(x.get("text"), str) else "" for x in value)
    return ""

def json_lines(file):
    # ijson handles incrementally parsed top-level arrays and messages arrays.
    prefix = file.read(3)
    start = 3 if prefix == b"\xef\xbb\xbf" else 0
    file.seek(start)
    first = b""
    while True:
        ch = file.read(1)
        if not ch or ch not in b" \t\r\n":
            first = ch
            break
    file.seek(start)
    if first not in (b"[", b"{"):
        raise ValueError("JSON must contain a messages array")
    try:
        for item in ijson.items(file, "item" if first == b"[" else "messages.item"):
            if isinstance(item, str):
                yield item+"\n"
                continue
            if not isinstance(item, dict):
                continue
            body = _text(item.get("text", item.get("content", item.get("message", ""))))
            if not body.strip():
                continue
            sender = next((item[k] for k in ("sender_name", "sender", "from", "name", "role") if isinstance(item.get(k), str)), "Unknown")
            date = next((item[k] for k in ("date", "timestamp", "time", "timestamp_ms") if isinstance(item.get(k), (str, int))), "")
            yield f"{date} {sender}: {body}".strip()+"\n"
    except (ijson.JSONError, UnicodeError, RecursionError, OverflowError) as e:
        raise ValueError("Invalid JSON export") from e

def pieces(filename, file):
    suffix = Path(filename_for(filename)).suffix.lower()
    if suffix==".json":
        yield from json_lines(file)
        return
    wrapper=io.TextIOWrapper(file, encoding="utf-8-sig", errors="strict")
    parser=TranscriptHTML() if suffix in {".html",".htm"} else None
    try:
        while True:
            text=wrapper.read(65536)
            if not text: break
            if parser:
                parser.feed(text)
                if len(parser.rawdata)>2*1024*1024:
                    raise ValueError("HTML contains an excessively large or malformed tag")
                yield parser.drain()
            else:
                yield text
        if parser:
            parser.close()
            yield parser.drain()
    except UnicodeError as e:
        raise ValueError("Export must use UTF-8 text") from e
    finally:
        wrapper.detach()

def segments(filename,file):
    buffer=""
    for piece in pieces(filename,file):
        piece=CONTROL.sub("",piece)
        buffer+=piece
        end=len(buffer)//SEGMENT_CHARS*SEGMENT_CHARS
        for pos in range(0,end,SEGMENT_CHARS):
            yield buffer[pos:pos+SEGMENT_CHARS]
        buffer=buffer[end:]
    if buffer:
        yield buffer

def parse_export(filename, raw):
    # Kept for callers that need small, in-memory exports.
    if len(raw)>MAX_BYTES:
        raise ValueError("Use the chunked import endpoint for large files")
    result="".join(segments(filename,io.BytesIO(raw))).strip()
    if not result: raise ValueError("No readable chat text found")
    return result

def store_export(cid, filename, file, import_id):
    """Atomically store all normalized text; history only shows a preview."""
    filename=filename_for(filename)
    count=0
    total=0
    nonempty=False
    preview=""
    with db.connect() as con:
        con.execute("INSERT INTO chat_imports(id,chat_id,filename) VALUES(?,?,?)",(import_id,cid,filename))
        for part in segments(filename,file):
            nonempty=nonempty or bool(part.strip())
            total+=len(part)
            if len(preview)<PREVIEW_CHARS:
                preview=(preview+part)[:PREVIEW_CHARS]
            con.execute("INSERT INTO import_segments(import_id,chat_id,seq,text) VALUES(?,?,?,?)",(import_id,cid,count,part))
            count+=1
        if not nonempty:
            raise ValueError("No readable chat text found")
        con.execute("UPDATE chat_imports SET characters=?,segments=? WHERE id=?",(total,count,import_id))
        shown=preview.strip()
        if total>PREVIEW_CHARS: shown+="\n\n[Preview — open full transcript to read all imported text.]"
        con.execute("INSERT INTO messages(chat_id,role,content,context) VALUES(?, 'import', ?, ?)",(cid,f"Imported chat: {filename}\n\n{shown}",import_id))
        con.execute("UPDATE chats SET updated=CURRENT_TIMESTAMP WHERE id=?",(cid,))
    return {"characters":total,"filename":filename,"import_id":import_id,"segments":count}

def retrieve(cid, query):
    """Bound retrieval across every imported archive in this chat, not just the last ten."""
    # Quote each term to prevent user text from becoming FTS operators.
    words=list(dict.fromkeys(re.findall(r"[^\W_]+",query.casefold(),re.UNICODE)))[:20]
    words=[w[:80] for w in words if len(w)>1]
    with db.connect() as con:
        recent=con.execute("SELECT text FROM import_segments WHERE chat_id=? ORDER BY id DESC LIMIT 3",(cid,)).fetchall()
        hits=[]
        if words:
            expression=" OR ".join('"'+w+'"' for w in words)
            try:
                hits=con.execute("""SELECT s.text FROM import_search JOIN import_segments s ON s.id=import_search.rowid
                    WHERE import_search MATCH ? AND s.chat_id=? ORDER BY bm25(import_search), s.id DESC LIMIT 4""",(expression,cid)).fetchall()
            except sqlite3.OperationalError:
                # SQLite builds without FTS5 still search locally without loading the archive.
                where=" OR ".join("text LIKE ?" for _ in words)
                hits=con.execute(f"SELECT text FROM import_segments WHERE chat_id=? AND ({where}) ORDER BY id DESC LIMIT 4",(cid,*["%"+w+"%" for w in words])).fetchall()
    return "".join(r["text"] for r in reversed(recent))[-PREVIEW_CHARS:], [r["text"] for r in hits]

def first_excerpt(cid):
    """Retain the start of the latest upload for exports sorted newest-first."""
    with db.connect() as con:
        row = con.execute("""SELECT text FROM import_segments WHERE chat_id=? AND seq=0
            ORDER BY id DESC LIMIT 1""", (cid,)).fetchone()
    return row["text"] if row else ""
