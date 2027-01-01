"""Bounded, inert chat-export parsing. Never execute markup or follow links."""
import json
import re
from html.parser import HTMLParser
from pathlib import Path

MAX_BYTES = 512 * 1024
MAX_CHARS = 100_000

class TranscriptHTML(HTMLParser):
    BLOCKS = {"p", "div", "section", "article", "li", "tr", "br", "h1", "h2", "h3", "blockquote"}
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

def _text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(x if isinstance(x, str) else x.get("text", "") if isinstance(x, dict) and isinstance(x.get("text"), str) else "" for x in value)
    return ""

def parse_export(filename: str, raw: bytes) -> str:
    if len(raw) > MAX_BYTES:
        raise ValueError("Chat export exceeds 512 KB")
    suffix = Path(filename).suffix.lower()
    if suffix not in {".txt", ".json", ".html", ".htm"}:
        raise ValueError("Use TXT, JSON or HTML chat exports")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Export must use UTF-8 text") from None
    if suffix == ".json":
        try:
            data = json.loads(text)
            records = data if isinstance(data, list) else data.get("messages") if isinstance(data, dict) else None
            if not isinstance(records, list):
                raise ValueError("JSON must contain a messages array")
            lines = []
            for item in records:
                if isinstance(item, str):
                    lines.append(item)
                    continue
                if not isinstance(item, dict):
                    continue
                body = _text(item.get("text", item.get("content", item.get("message", ""))))
                if not body.strip():
                    continue
                sender = next((item[k] for k in ("sender_name", "sender", "from", "name", "role")
                               if isinstance(item.get(k), str)), "Unknown")
                date = next((item[k] for k in ("date", "timestamp", "time", "timestamp_ms")
                             if isinstance(item.get(k), (str, int))), "")
                lines.append(f"{date} {sender}: {body}".strip())
            text = "\n".join(lines)
        except (json.JSONDecodeError, RecursionError) as e:
            raise ValueError("Invalid JSON export") from e
    elif suffix in {".html", ".htm"}:
        parser = TranscriptHTML()
        parser.feed(text)
        parser.close()
        text = "".join(parser.parts)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", text).strip()
    if not text:
        raise ValueError("No readable chat text found")
    if len(text) > MAX_CHARS:
        raise ValueError("Chat export exceeds 100,000 text characters; split it into smaller files")
    return text
