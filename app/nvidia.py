"""Thin NVIDIA NIM client with retries, streaming and model fallback."""
import json, logging, time
import httpx
import numpy as np
from .config import get_settings

log = logging.getLogger("nvidia")
client = httpx.Client(timeout=httpx.Timeout(120, connect=10))

def _headers():
    return {"Authorization": f"Bearer {get_settings().nvidia_api_key}", "Accept": "application/json"}

def _post(url: str, body: dict) -> dict:
    for attempt in range(3):
        try:
            r = client.post(url, headers=_headers(), json=body)
            if r.status_code != 429 and r.status_code < 500:
                r.raise_for_status()
                return r.json()
            log.warning("retryable status %s from %s", r.status_code, url)
        except httpx.TransportError as e:
            log.warning("network error: %s", e)
        time.sleep(2 ** attempt)
    raise RuntimeError("NVIDIA API unavailable")

def _body(model, messages, stream=False, temperature=None):
    s = get_settings()
    return {"model": model, "messages": messages, "stream": stream, "max_tokens": s.max_tokens,
            "temperature": s.temperature if temperature is None else temperature}

def complete(messages: list, model: str | None = None) -> str:
    s = get_settings()
    data = _post(f"{s.chat_url}/chat/completions",
                 _body(model or s.chat_model, messages, temperature=0.2))
    return (data["choices"][0]["message"].get("content") or "").strip()

def stream(messages: list):
    s = get_settings()
    for model in (s.chat_model, s.fallback_model):
        sent = False
        try:
            with client.stream("POST", f"{s.chat_url}/chat/completions", headers=_headers(),
                               json=_body(model, messages, stream=True)) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line.startswith("data: ") or line.endswith("[DONE]"):
                        continue
                    choices = json.loads(line[6:]).get("choices") or []
                    text = choices[0].get("delta", {}).get("content") if choices else None
                    if text:
                        sent = True
                        yield text
            if sent:
                return
        except httpx.HTTPError as e:
            log.error("model %s failed: %s", model, e)
            if sent:
                raise
    raise RuntimeError("No model returned a response")

def embed(texts: list[str], input_type: str) -> list[np.ndarray]:
    s, out = get_settings(), []
    for i in range(0, len(texts), 32):
        data = _post(f"{s.chat_url}/embeddings", {
            "model": s.embed_model, "input": texts[i:i + 32], "input_type": input_type,
            "encoding_format": "float", "truncate": "END"})
        for d in sorted(data["data"], key=lambda d: d["index"]):
            v = np.asarray(d["embedding"], dtype=np.float32)
            out.append(v / (np.linalg.norm(v) or 1))
    return out

def rerank(query: str, passages: list[str]) -> list[int]:
    s = get_settings()
    data = _post(f"{s.rerank_base}/{s.rerank_model}/reranking", {
        "model": s.rerank_model, "query": {"text": query[:4000]},
        "passages": [{"text": p} for p in passages], "truncate": "END"})
    return [r["index"] for r in sorted(data["rankings"], key=lambda r: -r["logit"])]
