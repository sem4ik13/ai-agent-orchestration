"""Ollama inference on loopback only. No shell, model downloads or tool calls."""
import json
import time
from functools import lru_cache
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .recording import prompt_metadata

MODEL = "qwen3.5:9b"
HOST = "http://127.0.0.1:11434"
OPTIONS = {"temperature": 0.2, "num_ctx": 4096, "num_batch": 128, "num_predict": 96}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(endpoint, data=None):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    body = None if data is None else json.dumps(data, ensure_ascii=False).encode()
    request = Request(HOST + "/api/" + endpoint, data=body,
                      headers={"Content-Type": "application/json"})
    with opener.open(request, timeout=300) as response:
        return json.load(response)


@lru_cache(maxsize=1)
def model_info():
    entry = next((e for e in api("tags")["models"] if e["name"] == MODEL), None)
    if not entry or not entry.get("digest"):
        raise ValueError("configured local model not available")
    return {"model": MODEL, "model_digest": entry["digest"],
            "ollama": api("version")["version"], "options": OPTIONS}


def infer(prompt, choices, seed):
    schema = {"type": "object", "properties": {
        "choice": {"type": "string", "enum": choices},
        "summary": {"type": "string", "maxLength": 240}},
        "required": ["choice", "summary"], "additionalProperties": False}
    metadata = model_info()
    started = time.perf_counter()
    data = api("chat", {"model": MODEL, "think": False, "stream": False,
                        "options": {**OPTIONS, "seed": seed}, "format": schema,
                        "messages": [{"role": "user", "content": prompt}]})
    elapsed = time.perf_counter() - started
    if not data.get("done") or data.get("done_reason") != "stop":
        raise ValueError("incomplete inference")
    reply = json.loads(data["message"]["content"])
    if (not isinstance(reply, dict) or set(reply) != {"choice", "summary"}
            or reply["choice"] not in choices or not isinstance(reply["summary"], str)
            or not 1 <= len(reply["summary"].strip()) <= 240):
        raise ValueError("unexpected answer")
    usage = {**metadata, **prompt_metadata(prompt), "seed": seed, "input": data["prompt_eval_count"], "output": data["eval_count"],
             "wall_ms": round(elapsed * 1000), "load_ms": round(data["load_duration"] / 1e6)}
    return reply, usage
