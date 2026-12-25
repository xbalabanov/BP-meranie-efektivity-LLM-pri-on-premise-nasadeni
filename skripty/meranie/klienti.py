"""Streamovací klienti (TTFT meraný na strane klienta): OpenAI-kompatibilné API a natívne Ollama API."""

import json
import time
import urllib.error
import urllib.request

# ======================================================================
# Klienti so streamingom (TTFT meraný na strane klienta)
# ======================================================================


def _post_stream(url, payload, timeout):
    """Posle poziadavku a vrati odpoved, ktora sa cita postupne"""
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )

    try:
        return urllib.request.urlopen(request, timeout=timeout)

    except urllib.error.HTTPError as e:
        # Do chyby pridame text od servera, napr. "model not found" alebo "thinking not supported"
        try:
            body = e.read().decode("utf-8", "ignore").strip()

            if body.startswith("{"):
                server_error = json.loads(body).get("error")
                if server_error:
                    body = server_error

        except Exception:
            body = ""
        if body:
            e.msg = f"{e.msg} – {str(body)[:300]}"
        raise  # chybu posleme dalej, spracuje ju compare_frameworks.py


def run_openai(fw, messages, max_tokens, context, timeout=900):
    """OpenAI-kompatibilné /v1/chat/completions (llama.cpp, LM Studio, MLX-LM, vLLM...)."""
    url = fw["base_url"].rstrip("/") + "/chat/completions"

    payload = {
        "model": fw["model"],
        "messages": messages,
        "stream": True,
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream_options": {"include_usage": True},
    }

    # Nastavenia navyze z konfiguracie, napr. vypnutie thinking
    payload.update(fw.get("extra_body") or {})

    ttft = None
    content = []
    reasoning = []
    usage = {}
    timings = {}
    finish = None

    t0 = time.perf_counter()

    with _post_stream(url, payload, timeout) as response:
        for raw in response:
            # Server posiela riadky tvaru "data: {...}" alebo "data: [DONE]". Ak je riadok prázdny, ignorujeme ho.
            line = raw.decode("utf-8", "ignore").strip()

            if not line.startswith("data:"):
                continue

            data = line[5:].strip()
            if data == "[DONE]":
                break

            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue

            if chunk.get("usage"):
                usage = chunk["usage"]
            if chunk.get("timings"):
                timings = chunk["timings"]  # llama.cpp posiela presné časy servera

            for choice in chunk.get("choices") or []:
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]

                delta = choice.get("delta") or {}
                text = delta.get("content") or ""

                # Nazov pola s uvazovanim zavisi od frameworku
                thinking = (
                    delta.get("reasoning_content") or delta.get("reasoning") or ""
                )

                # Prvy neprazdny text = prvy token. Prazdne spravy neratame
                if ttft is None and (text or thinking):
                    ttft = time.perf_counter() - t0

                content.append(text)
                reasoning.append(thinking)

    total = time.perf_counter() - t0

    if finish is None:
        raise RuntimeError("stream skončil bez finish_reason")

    # Pocet tokenov berieme iba od servera. Pocet sprav sa neda pouzit, lebo jedna sprava moze obsahovat viacero tokenov
    output_tokens = usage.get("completion_tokens")
    token_source = "usage"

    if output_tokens is None:
        output_tokens = timings.get("predicted_n")
        token_source = "timings"

    if output_tokens is None:
        token_source = "unavailable"

    in_tokens = usage.get("prompt_tokens")
    if not in_tokens:
        in_tokens = timings.get("prompt_n")

    details = usage.get("completion_tokens_details") or {}

    # Ak server neposlal cas, do vysledku aptri None
    server_timings = None
    if timings:
        server_timings = timings

    return {
        "ttft": ttft,
        "total": total,
        "content": "".join(content),
        "reasoning": "".join(reasoning),
        "out_tokens": output_tokens,
        "in_tokens": in_tokens,
        "reasoning_tokens": details.get("reasoning_tokens"),
        "finish_reason": finish,
        "server_timings": server_timings,
        "token_source": token_source,
    }


def run_ollama(fw, messages, max_tokens, context, timeout=900):
    """Natívne Ollama /api/chat – umožňuje nastaviť num_ctx a vypnúť thinking."""
    url = fw["base_url"].rstrip("/") + "/api/chat"

    payload = {
        "model": fw["model"],
        "messages": messages,
        "stream": True,
        "think": False,
        "options": {"temperature": 0, "num_ctx": context, "num_predict": max_tokens},
    }
    payload.update(fw.get("extra_body") or {})

    ttft = None
    content = []
    reasoning = []
    final = None  # Posledna sprava, obsahuje pocty tokenov a casy

    t0 = time.perf_counter()
    try:
        response = _post_stream(url, payload, timeout)
    except urllib.error.HTTPError as e:
        # Model bez podpora thinking vrati chybu 400, skusime to bez "think"

        if e.code == 400 and "think" in payload:  # model bez podpory thinking
            payload.pop("think")
            response = _post_stream(url, payload, timeout)
        else:
            raise

    with response:
        for raw in response:
            # Ollama posiela na kazdom riadku jeden JSON
            line = raw.decode("utf-8", "ignore").strip()
            if not line:
                continue
            chunk = json.loads(line)
            if chunk.get("error"):
                raise RuntimeError(str(chunk["error"]))

            message = chunk.get("message") or {}
            text = message.get("content") or ""
            thinking = message.get("thinking") or ""

            # Prvy neprazdny text = prvy token. Prazdne spravy neratame
            if ttft is None and (text or thinking):
                ttft = time.perf_counter() - t0
            content.append(text)
            reasoning.append(thinking)

            if chunk.get("done"):
                final = chunk
                break

    if final is None:
        raise RuntimeError("Ollama stream skončil bez done=true")
    total = time.perf_counter() - t0

    # Ulozime iba tie casy servera, ktpre ollama naozaj posiela
    server_timings = {}
    for name in OLLAMA_TIMINGS:
        if name in final:
            server_timings[name] = final[name]
    if len(server_timings) == 0:
        server_timings = None

    return {
        "ttft": ttft,
        "total": total,
        "content": "".join(content),
        "reasoning": "".join(reasoning),
        "out_tokens": final.get("eval_count"),
        "in_tokens": final.get("prompt_eval_count"),
        "reasoning_tokens": None,
        "finish_reason": final.get("done_reason"),
        "server_timings": server_timings,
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
