"""Streamovací klienti (TTFT meraný na strane klienta): OpenAI-kompatibilné API a natívne Ollama API."""

import json
import time
import urllib.error
import urllib.request


# ======================================================================
# Klienti so streamingom (TTFT meraný na strane klienta)
# ======================================================================
def _post_stream(url, payload, timeout):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        # Text od servera (napr. "model '…' not found") patrí do chyby, nie len "Not Found".
        try:
            body = e.read().decode("utf-8", "ignore").strip()
            body = (
                json.loads(body).get("error") if body.startswith("{") else body
            ) or body
        except Exception:
            body = ""
        if body:
            e.msg = f"{e.msg} – {str(body)[:300]}"
        raise


def run_openai(fw, messages, max_tokens, context, timeout=900):
    """OpenAI-kompatibilné /v1/chat/completions (llama.cpp, LM Studio, MLX-LM, vLLM...)."""
    payload = {
        "model": fw["model"],
        "messages": messages,
        "stream": True,
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream_options": {"include_usage": True},
    }
    payload.update(fw.get("extra_body") or {})
    t0 = time.perf_counter()
    ttft, content, reasoning = None, [], []
    usage, timings, finish = None, None, None
    with _post_stream(
        fw["base_url"].rstrip("/") + "/chat/completions", payload, timeout
    ) as r:
        for raw in r:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                ch = json.loads(data)
            except json.JSONDecodeError:
                continue
            if ch.get("usage"):
                usage = ch["usage"]
            if ch.get("timings"):
                timings = ch["timings"]  # llama.cpp posiela presné časy servera
            for c in ch.get("choices") or []:
                finish = c.get("finish_reason") or finish
                d = c.get("delta") or {}
                txt = d.get("content") or ""
                rs = d.get("reasoning_content") or d.get("reasoning") or ""
                if txt or rs:
                    if ttft is None:
                        ttft = time.perf_counter() - t0
                content.append(txt)
                reasoning.append(rs)
    total = time.perf_counter() - t0
    if finish is None:
        raise RuntimeError("stream skončil bez finish_reason")
    out_tok = (usage or {}).get("completion_tokens")
    token_source = "usage"
    if out_tok is None:
        out_tok, token_source = (timings or {}).get("predicted_n"), "timings"
    if out_tok is None:
        token_source = "unavailable"  # jedna správa môže obsahovať viac tokenov
    in_tok = (usage or {}).get("prompt_tokens") or (timings or {}).get("prompt_n")
    details = (usage or {}).get("completion_tokens_details") or {}
    return {
        "ttft": ttft,
        "total": total,
        "content": "".join(content),
        "reasoning": "".join(reasoning),
        "out_tokens": out_tok,
        "in_tokens": in_tok,
        "reasoning_tokens": details.get("reasoning_tokens"),
        "finish_reason": finish,
        "server_timings": timings,
        "token_source": token_source,
    }


def run_ollama(fw, messages, max_tokens, context, timeout=900):
    """Natívne Ollama /api/chat – umožňuje nastaviť num_ctx a vypnúť thinking."""
    payload = {
        "model": fw["model"],
        "messages": messages,
        "stream": True,
        "think": False,
        "options": {"temperature": 0, "num_ctx": context, "num_predict": max_tokens},
    }
    payload.update(fw.get("extra_body") or {})
    t0 = time.perf_counter()
    ttft, content, reasoning, final = None, [], [], {}
    try:
        resp = _post_stream(fw["base_url"].rstrip("/") + "/api/chat", payload, timeout)
    except urllib.error.HTTPError as e:
        if e.code == 400 and "think" in payload:  # model bez podpory thinking
            payload.pop("think")
            resp = _post_stream(
                fw["base_url"].rstrip("/") + "/api/chat", payload, timeout
            )
        else:
            raise
    with resp as r:
        for raw in r:
            line = raw.decode("utf-8", "ignore").strip()
            if not line:
                continue
            ch = json.loads(line)
            if ch.get("error"):
                raise RuntimeError(str(ch["error"]))
            msg = ch.get("message") or {}
            txt, rs = msg.get("content") or "", msg.get("thinking") or ""
            if (txt or rs) and ttft is None:
                ttft = time.perf_counter() - t0
            content.append(txt)
            reasoning.append(rs)
            if ch.get("done"):
                final = ch
                break
    if not final:
        raise RuntimeError("Ollama stream skončil bez done=true")
    total = time.perf_counter() - t0
    return {
        "ttft": ttft,
        "total": total,
        "content": "".join(content),
        "reasoning": "".join(reasoning),
        "out_tokens": final.get("eval_count"),
        "in_tokens": final.get("prompt_eval_count"),
        "reasoning_tokens": None,
        "finish_reason": final.get("done_reason"),
        "server_timings": {k: final.get(k) for k in OLLAMA_TIMINGS if k in final}
        or None,
        "token_source": "ollama",
    }


# Časy servera v ns, ukladajú sa popri časoch klienta.
OLLAMA_TIMINGS = (
    "total_duration",
    "load_duration",
    "prompt_eval_count",
    "prompt_eval_duration",
    "eval_count",
    "eval_duration",
)


CLIENTS = {"openai": run_openai, "ollama": run_ollama}
