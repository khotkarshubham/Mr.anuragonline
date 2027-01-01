"""Thin NVIDIA NIM client with retries, streaming and model fallback."""
import json, logging, time
import httpx
import numpy as np
from .config import get_settings

log = logging.getLogger("nvidia")
client = httpx.Client(timeout=httpx.Timeout(45, connect=8))

def _headers():
    return {"Authorization": f"Bearer {get_settings().nvidia_api_key}", "Accept": "application/json"}

def _post(url: str, body: dict, timeout=25, attempts=2) -> dict:
    for attempt in range(attempts):
        try:
            r = client.post(url, headers=_headers(), json=body, timeout=httpx.Timeout(timeout, connect=8))
            if r.status_code != 429 and r.status_code < 500:
                r.raise_for_status()
                return r.json()
            log.warning("retryable status %s from %s", r.status_code, url)
        except httpx.TransportError as e:
            log.warning("network error: %s", e)
        if attempt+1<attempts: time.sleep(2 ** attempt)
    raise RuntimeError("NVIDIA API unavailable")

def _body(model, messages, stream=False, temperature=None, max_tokens=None):
    s = get_settings()
    return {"model": model, "messages": messages, "stream": stream, "max_tokens": s.max_tokens if max_tokens is None else max_tokens,
            "temperature": s.temperature if temperature is None else temperature}

def complete(messages: list, model: str | None = None, *, max_tokens: int | None = None) -> str:
    s = get_settings()
    for candidate in dict.fromkeys([model or s.chat_model, s.chat_model, s.fallback_model]):
        if not candidate: continue
        try:
            data=_post(f"{s.chat_url}/chat/completions", _body(candidate,messages,temperature=0.2,max_tokens=max_tokens), timeout=75 if max_tokens else 35, attempts=1)
            choice = data["choices"][0]
            text = (choice["message"].get("content") or "").strip()
            if text and choice.get("finish_reason") != "length":
                log.info("Completion served by %s", candidate)
                return text
        except Exception as e:
            log.warning("Completion model %s unavailable (%s)",candidate,type(e).__name__)
    raise RuntimeError("No completion model available")

def stream(messages: list):
    s = get_settings()
    for model in dict.fromkeys([s.chat_model, s.fallback_model]):
        if not model: continue
        sent = False
        ended = False
        try:
            with client.stream("POST", f"{s.chat_url}/chat/completions", headers=_headers(),
                               json=_body(model, messages, stream=True), timeout=httpx.Timeout(90, connect=8)) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        ended = True
                        break
                    event = json.loads(payload)
                    if event.get("error"): raise ValueError("Provider stream error")
                    choices = event.get("choices") or []
                    if choices and choices[0].get("finish_reason") == "length":
                        raise ValueError("Provider output reached token limit")
                    if choices and choices[0].get("finish_reason"):
                        ended = True
                    text = choices[0].get("delta", {}).get("content") if choices else None
                    if text:
                        sent = True
                        yield text
            if sent and ended:
                log.info("Reply served by %s", model)
                return
            if sent:
                raise ValueError("Provider stream ended prematurely")
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.warning("Model %s failed (%s)", model, type(e).__name__)
            if sent:
                raise
    raise RuntimeError("No model returned a response")

def embed(texts: list[str], input_type: str) -> list[np.ndarray]:
    s, out = get_settings(), []
    for i in range(0, len(texts), 8):
        data = _post(f"{s.chat_url}/embeddings", {
            "model": s.embed_model, "input": texts[i:i + 8], "input_type": input_type,
            "encoding_format": "float", "truncate": "END"}, timeout=12, attempts=1)
        if len(data["data"]) != len(texts[i:i+8]): raise ValueError("Incomplete embedding response")
        for d in sorted(data["data"], key=lambda d: d["index"]):
            v = np.asarray(d["embedding"], dtype=np.float32)
            out.append(v / (np.linalg.norm(v) or 1))
    return out

def rerank(query: str, passages: list[str]) -> list[int]:
    s = get_settings()
    data = _post(f"{s.rerank_base}/{s.rerank_model}/reranking", {
        "model": s.rerank_model, "query": {"text": query[:4000]},
        "passages": [{"text": p} for p in passages], "truncate": "END"}, timeout=8, attempts=1)
    return [r["index"] for r in sorted(data["rankings"], key=lambda r: -r["logit"])]
