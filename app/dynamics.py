"""Bounded longitudinal transcript evidence; never equate message counts with attraction."""
import json
import re
import sqlite3
from collections import Counter
from . import db

# Recognize common WhatsApp text headers. Other formats still get stratified text
# evidence; do not invent counts for arbitrary HTML, prose or unknown formats.
HEADER = re.compile(r"^\s*\[?(\d{1,4}[./-]\d{1,2}[./-]\d{1,4})[, ]+\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*[APap][Mm])?\]?\s*(?:-\s*)?([^:\r\n]{1,80}):")
MAX_WINDOWS = 16
WINDOW_CHARS = 1600
VERSION = 1
BROAD = re.compile(r"\b(?:overall|dynamics?|whole chat|entire chat|full chat|relationship potential|romantic (?:potential|capabilities|interest)|does (?:she|he|they) like me|interest level|how (?:is|has) (?:our|the) (?:chat|connection|relationship)|patterns?|over time|progression|timeline)\b", re.I)

def is_overall(request):
    clean=request.strip().lower().strip("?.! ")
    return clean in {"check","analyze","analyse","read the tone","analyze this chat","analyse this chat","check chat"} or bool(BROAD.search(clean))

def positions(count, limit):
    if count<=0 or limit<=0: return []
    if count<=limit: return list(range(count))
    if limit==1: return [count//2]
    return [i*(count-1)//(limit-1) for i in range(limit)]

def _stats(import_id):
    """Stream all segments once for recognizable message headers; bounded memory."""
    counts=Counter()
    overflow=0
    first=last=None
    matched=0
    pending=""
    discarding=False
    def consume(line):
        nonlocal first,last,matched,overflow
        match=HEADER.match(line)
        if not match:return
        date,sender=match.groups()
        sender=sender.strip()
        if not sender:return
        matched+=1
        first=first or date
        last=date
        # Bound memory in malicious or group exports; report omitted counts.
        if sender in counts or len(counts)<64: counts[sender]+=1
        else: overflow+=1
    with db.connect() as con:
        for row in con.execute("SELECT text FROM import_segments WHERE import_id=? ORDER BY seq",(import_id,)):
            parts=row["text"].split("\n")
            if len(parts)==1:
                if not discarding:
                    pending+=parts[0]
                    if len(pending)>512:
                        consume(pending[:512]);pending="";discarding=True
                continue
            if not discarding: consume(pending+parts[0])
            for line in parts[1:-1]: consume(line)
            pending=parts[-1];discarding=False
        if pending and not discarding:consume(pending)
    return {"recognized_timestamped_headers":matched,"sender_header_counts":dict(counts.most_common(12)),
            "other_sender_headers":overflow+sum(v for _,v in counts.most_common()[12:]) if matched else 0,
            "first_date_in_file_order":first,"last_date_in_file_order":last}

def cached_stats(import_id):
    with db.connect() as con:
        row=con.execute("SELECT version,stats FROM archive_dynamics WHERE import_id=?",(import_id,)).fetchone()
    if row and row["version"]==VERSION:return json.loads(row["stats"])
    stats=_stats(import_id)
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO archive_dynamics VALUES(?,?,?)",(import_id,VERSION,json.dumps(stats,ensure_ascii=False)))
    return stats

THEMES = {
    "care_and_support": ("take care","rest","tabiyat","khayal","support","thik","theek","काळजी","ठीक"),
    "shared_plans": ("meet","coffee","chai","milte","milna","plan","चल","भेट"),
    "warmth_and_banter": ("miss","cute","joke","haha","yaar","bhai","भाई","मिस"),
    "boundaries_or_friction": ("space","sorry","stop","not comfortable","busy","nahi","मत","नको"),
}

def _theme_evidence(cid):
    """Find a few additional potentially relevant cues, even between sampled periods."""
    result=[]
    with db.connect() as con:
        for theme,terms in THEMES.items():
            expression=" OR ".join('"'+term+'"' for term in terms)
            try:
                row=con.execute("""SELECT a.filename,s.seq,s.text FROM import_search
                    JOIN import_segments s ON s.id=import_search.rowid JOIN chat_imports a ON a.id=s.import_id
                    WHERE import_search MATCH ? AND s.chat_id=?
                    ORDER BY bm25(import_search), s.id DESC LIMIT 1""",(expression,cid)).fetchone()
            except sqlite3.OperationalError:
                # Avoid repeated full scans on huge archives without FTS; the
                # distributed evidence and local structural scan remain available.
                continue
            if row:
                low=row["text"].casefold()
                at=min((low.find(term) for term in terms if term in low),default=0)
                start=max(0,at-350)
                result.append({"cue_search":theme,"filename":row["filename"],"segment":row["seq"]+1,
                               "text":row["text"][start:start+800]})
    return result

def snapshot(cid, detailed=False):
    """Include beginning/middle/end excerpts across uploads, with explicit coverage."""
    with db.connect() as con:
        archives=con.execute("""SELECT a.id,a.filename,a.characters,a.segments FROM chat_imports a
            WHERE a.chat_id=? ORDER BY a.rowid""",(cid,)).fetchall()
    if not archives:return ""
    # Spread windows across archives, not just the latest. At most 16 windows.
    selected=positions(len(archives),min(len(archives),MAX_WINDOWS))
    budget=MAX_WINDOWS//len(selected)
    result={"archive_count":len(archives),"archives_sampled":len(selected),"total_characters":sum(a["characters"] for a in archives),
            "coverage":"Evenly distributed file-order excerpts, not exhaustive semantic reading. Dates may be reverse ordered; use timestamps when clear. Different uploads may overlap or describe different people. Do not sum overlapping exports or equate counts with emotion.","archives":[]}
    for i in selected:
        a=archives[i]
        seqs=positions(a["segments"],budget)
        with db.connect() as con:
            excerpts=[]
            for seq in seqs:
                row=con.execute("SELECT text FROM import_segments WHERE import_id=? AND seq=?",(a["id"],seq)).fetchone()
                if row:
                    # Use a distinct slice at each location; for last segment include end.
                    raw=row["text"]
                    excerpt=raw if len(raw)<=WINDOW_CHARS else raw[:WINDOW_CHARS//2]+"\n[...excerpt gap...]\n"+raw[-WINDOW_CHARS//2:]
                    excerpts.append({"segment":seq+1,"text":excerpt})
        info={"archive_number":i+1,"filename":a["filename"],"segments":a["segments"],
              "characters":a["characters"],"sampled_segments":len(excerpts),"excerpts":excerpts}
        if detailed:info["local_header_scan"]=cached_stats(a["id"])
        result["archives"].append(info)
    if detailed and len(selected)<len(archives):
        # Every archive is scanned, even when the window budget limits excerpts.
        # Keep only per-archive aggregate counts in memory, not transcript content.
        result["unsampled_archive_header_counts"]={"archives":len(archives)-len(selected),
            "recognized_timestamped_headers":sum(cached_stats(a["id"])["recognized_timestamped_headers"]
                for i,a in enumerate(archives) if i not in selected)}
    if detailed:
        result["additional_keyword_cues"]=_theme_evidence(cid)
        result["cue_warning"]="Keyword hits are supplementary context, not classifications, proof, or frequencies."
    return json.dumps(result,ensure_ascii=False)
