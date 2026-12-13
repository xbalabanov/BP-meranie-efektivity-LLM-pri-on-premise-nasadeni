#!/usr/bin/env python3
"""
compare_frameworks.py – rovnaký FinQA test na viacerých frameworkoch, jeden po druhom.

Frameworky sa testujú POSTUPNE (nie súčasne): na 16 GB by sa viac modelov naraz
nezmestilo do pamäte a merania by sa navzájom ovplyvňovali. Skript každý server
(ak má zadaný start_cmd) sám spustí, počká, kým odpovedá, zmeria ho a vypne.

Každý beh (framework × opakovanie) dostane vlastný priečinok vysledky/<run_id>/:
    run.json        metadáta: platforma, verzie, model, nastavenia, cold start, stav
    requests.jsonl  jeden riadok na otázku: celá odpoveď, časy, tokeny, hodnotenie
    monitor.csv     časový rad pamäte, výkonu a vyťaženia (predvolene každých 200 ms)
    server.log      stdout a stderr servera frameworku
Ukladajú sa len primárne dáta – tok/s, energiu a presnosť počíta až analyza.py.
Zapisuje sa priebežne, takže aj prerušený beh nechá platné dáta (stav v run.json).

Použitie:
    python3 skripty/compare_frameworks.py --init      # vytvorí config (Mac: frameworks_mac.json) na úpravu
    python3 skripty/compare_frameworks.py --n 10      # všetky zapnuté frameworky, 3 opakovania
    python3 skripty/compare_frameworks.py --n 10 --only ollama --reps 1
    python3 skripty/compare_frameworks.py --n 10 --power      # Mac: raz sa spýta heslo pre powermetrics

Každé opakovanie server znovu spustí (vlastný cold start). Čas do prvého tokenu
(TTFT) sa meria na strane klienta cez streaming – rovnako pre všetky frameworky.
Iba štandardná knižnica; voliteľne psutil (pamäť, CPU) a pynvml (NVIDIA).
"""
import argparse, csv, datetime, hashlib, json, os, platform, re, shlex, signal, socket
import math, random, subprocess, sys, threading, time
import urllib.request, urllib.error, urllib.parse
from datasety.finqa import evaluate, SCORING_VERSION
from datasety import booksql

# Koreň repozitára – cesty fungujú bez ohľadu na to, odkiaľ sa skript spustí.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ======================================================================
# Predvolená konfigurácia (pomocou --init sa zapíše do --config)
# ======================================================================
GGUF = "unsloth/gemma-4-E4B-it-GGUF:Q4_K_M"   # OVERIŤ názov na huggingface.co
DEFAULT_CONFIG = {
    "_poznamka": "Pre férové porovnanie použi vo všetkých GGUF frameworkoch ten istý súbor. "
                 "enabled=false framework preskočí. Ak start_cmd chýba, skript počká, "
                 "kým server spustíš ručne. extra_body sa pridá do každej požiadavky. "
                 "platform=null -> zistí sa automaticky (napr. m5, rtx4090). "
                 "model_slug a quant tvoria názov priečinka behu; model_file je voliteľná "
                 "cesta ku GGUF (llama.cpp ju inak zistí cez /props).",
    "platform": None,
    "context": 16384,
    "frameworks": [
        {
            "name": "llama.cpp",
            "enabled": True,
            "api": "openai",
            "backend": "Metal",
            "base_url": "http://localhost:8080/v1",
            "model": GGUF,
            "model_slug": "gemma4-e4b",
            "quant": "Q4_K_M",
            "start_cmd": f"llama-server -hf {GGUF} -c 16384 --jinja --reasoning off --port 8080 -ngl 99",
            "stop_cmd": None,
            "version_cmd": "llama-server --version",
            "process_names": ["llama-server"],
            "extra_body": {}
        },
        {
            "name": "ollama",
            "enabled": True,
            "api": "ollama",
            "backend": "Metal",
            "base_url": "http://localhost:11434",
            "model": f"hf.co/{GGUF}",
            "model_slug": "gemma4-e4b",
            "quant": "Q4_K_M",
            "start_cmd": None,
            "stop_cmd": f"ollama stop hf.co/{GGUF}",
            "version_cmd": "ollama --version",
            "process_names": ["ollama"],
            "extra_body": {}
        },
        {
            "name": "lmstudio",
            "enabled": False,
            "api": "openai",
            "backend": "Metal",
            "base_url": "http://localhost:1234/v1",
            "model": "bp-gemma4-e4b",
            "model_slug": "gemma4-e4b",
            "quant": "Q4_K_M",
            "start_mode": "oneshot",
            "start_cmd": "lms load gemma-4-e4b-it --identifier bp-gemma4-e4b --context-length 16384 --gpu max --parallel 1 -y && lms server start --port 1234",
            "stop_cmd": "lms server stop",
            "version_cmd": "lms version",
            "process_names": ["LM Studio", "lms"],
            "extra_body": {"reasoning_effort": "none", "repeat_penalty": 1.0}
        },
        {
            "name": "mlx-lm",
            "enabled": False,
            "api": "openai",
            "backend": "MLX",
            "base_url": "http://localhost:8081/v1",
            "model": "mlx-community/gemma-4-e4b-it-4bit",
            "model_slug": "gemma4-e4b",
            "quant": "mlx-4bit",
            "start_cmd": ".venv/bin/mlx_lm.server --model mlx-community/gemma-4-e4b-it-4bit --port 8081",
            "stop_cmd": None,
            "version_cmd": ".venv/bin/python -c \"import mlx_lm; print(mlx_lm.__version__)\"",
            "process_names": ["mlx_lm.server"],
            "extra_body": {"chat_template_kwargs": {"enable_thinking": False}}
        }
    ]
}

PROMPTS = {
    "answer": (
        "You are a financial analyst. Answer the question using the report excerpt "
        "and the table. Reply with ONLY the final answer: a single number "
        "(no units, no % sign, no explanation), or 'yes'/'no' if asked. "
        "Express percentages and percentage-point differences as decimal ratios "
        "(for example, 14.46% as 0.1446)."
    ),
    "cot": (
        "You are a financial analyst. Answer the question using the report excerpt "
        "and the table. Briefly show the calculation step by step. On the last line "
        "write exactly 'Final answer: X' where X is a single number (no units, "
        "no % sign) or 'yes'/'no'. Express percentages and percentage-point "
        "differences as decimal ratios (for example, 14.46% as 0.1446)."
    ),
}


# ======================================================================
# FinQA: prompt a vyhodnotenie (rovnaké ako vo finqa_test.py)
# ======================================================================
def format_table(table):
    return "\n".join(" | ".join(str(c) for c in row) for row in table)


def build_prompt(item):
    pre = " ".join(item.get("pre_text", []))
    post = " ".join(item.get("post_text", []))
    return (f"Report text (before table):\n{pre}\n\n"
            f"Table:\n{format_table(item.get('table', []))}\n\n"
            f"Report text (after table):\n{post}\n\n"
            f"Question: {item['qa']['question']}\nAnswer:")


OP_CATEGORY = {"divide": "ratio", "subtract": "difference", "add": "sum",
               "multiply": "product", "greater": "comparison"}


def question_category(item):
    """Kategória otázky z programu riešenia FinQA (qa.program), napr.
    'subtract(153.7, 139.9), divide(#0, 139.9)' -> ratio, 2 kroky.
    category = typ poslednej operácie, steps = počet operácií,
    evidence = odkiaľ sú čísla (table / text / table+text podľa qa.gold_inds).
    analyza.py to vie prepočítať z datasetu podľa question_id."""
    ops = re.findall(r"([a-z_]+)\(", item["qa"].get("program", ""))
    last = ops[-1] if ops else None
    if last is None:
        cat = "unknown"
    elif last.startswith("table_"):
        cat = "table_agg"
    else:
        cat = OP_CATEGORY.get(last, "other")
    kinds = sorted({k.split("_")[0] for k in (item["qa"].get("gold_inds") or {})})
    return {"category": cat, "steps": len(ops), "evidence": "+".join(kinds) or None}


# ======================================================================
# Klienti so streamingom (TTFT meraný na strane klienta)
# ======================================================================
def _post_stream(url, payload, timeout):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        # Text od servera (napr. "model '…' not found") patrí do chyby, nie len "Not Found".
        try:
            body = e.read().decode("utf-8", "ignore").strip()
            body = (json.loads(body).get("error") if body.startswith("{") else body) or body
        except Exception:
            body = ""
        if body:
            e.msg = f"{e.msg} – {str(body)[:300]}"
        raise


def run_openai(fw, messages, max_tokens, context, timeout=900):
    """OpenAI-kompatibilné /v1/chat/completions (llama.cpp, LM Studio, MLX-LM, vLLM...)."""
    payload = {"model": fw["model"], "messages": messages, "stream": True,
               "temperature": 0, "max_tokens": max_tokens,
               "stream_options": {"include_usage": True}}
    payload.update(fw.get("extra_body") or {})
    t0 = time.perf_counter()
    ttft, content, reasoning = None, [], []
    usage, timings, finish = None, None, None
    with _post_stream(fw["base_url"].rstrip("/") + "/chat/completions", payload, timeout) as r:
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
                timings = ch["timings"]            # llama.cpp posiela presné časy servera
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
    return {"ttft": ttft, "total": total, "content": "".join(content),
            "reasoning": "".join(reasoning), "out_tokens": out_tok, "in_tokens": in_tok,
            "reasoning_tokens": details.get("reasoning_tokens"), "finish_reason": finish,
            "server_timings": timings,
            "token_source": token_source}


def run_ollama(fw, messages, max_tokens, context, timeout=900):
    """Natívne Ollama /api/chat – umožňuje nastaviť num_ctx a vypnúť thinking."""
    payload = {"model": fw["model"], "messages": messages, "stream": True, "think": False,
               "options": {"temperature": 0, "num_ctx": context, "num_predict": max_tokens}}
    payload.update(fw.get("extra_body") or {})
    t0 = time.perf_counter()
    ttft, content, reasoning, final = None, [], [], {}
    try:
        resp = _post_stream(fw["base_url"].rstrip("/") + "/api/chat", payload, timeout)
    except urllib.error.HTTPError as e:
        if e.code == 400 and "think" in payload:        # model bez podpory thinking
            payload.pop("think")
            resp = _post_stream(fw["base_url"].rstrip("/") + "/api/chat", payload, timeout)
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
    return {"ttft": ttft, "total": total, "content": "".join(content),
            "reasoning": "".join(reasoning), "out_tokens": final.get("eval_count"),
            "in_tokens": final.get("prompt_eval_count"), "reasoning_tokens": None,
            "finish_reason": final.get("done_reason"),
            "server_timings": {k: final.get(k) for k in OLLAMA_TIMINGS if k in final} or None,
            "token_source": "ollama"}


# Časy servera v ns, ukladajú sa popri časoch klienta.
OLLAMA_TIMINGS = ("total_duration", "load_duration", "prompt_eval_count",
                  "prompt_eval_duration", "eval_count", "eval_duration")


CLIENTS = {"openai": run_openai, "ollama": run_ollama}


# ======================================================================
# Správa serverov
# ======================================================================
def health_url(fw):
    base = fw["base_url"].rstrip("/")
    return base + ("/api/tags" if fw["api"] == "ollama" else "/models")


def is_up(fw):
    try:
        with urllib.request.urlopen(health_url(fw), timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def wait_until_up(fw, timeout_s, proc=None):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if is_up(fw):
            return True
        if proc is not None and proc.poll() is not None:
            return False                       # server skončil (napr. nezmestil sa do pamäte)
        time.sleep(0.25)                       # jemnejšie, aby load_time nemal krok 1 s
    return False


class CleanupError(RuntimeError):
    """Ďalší model sa nesmie načítať, kým nie je potvrdené uvoľnenie predošlého."""


def port_in_use(fw):
    url = urllib.parse.urlparse(fw["base_url"])
    try:
        with socket.create_connection((url.hostname, url.port or (443 if url.scheme == "https" else 80)),
                                      timeout=2):
            return True
    except ConnectionRefusedError:
        return False
    except OSError as error:
        raise CleanupError(f"Nedá sa overiť port {fw['base_url']}: {error}") from error


def wait_for_release(check, label, timeout_s=30):
    deadline = time.monotonic() + timeout_s
    while not check():
        if time.monotonic() >= deadline:
            raise CleanupError(f"{label}: uvoľnenie nebolo potvrdené do {timeout_s} s")
        time.sleep(.25)


def stop_process_group(proc, timeout_s=20):
    """Reapnúť shell nestačí: počkať na celú vlastnú skupinu vrátane modelového procesu."""
    if proc is None:
        return

    def alive():
        running = proc.poll() is None  # zároveň reapne ukončený priamy proces
        if os.name != "posix":
            return running
        try:
            os.killpg(proc.pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            # macOS môže počas zániku osirelých potomkov krátko vrátiť EPERM.
            # Neznámy stav nie je potvrdenie ukončenia; počkať na ESRCH.
            return True

    for sig, timeout in ((signal.SIGTERM, timeout_s), (signal.SIGKILL, 5)):
        if not alive():
            return
        try:
            if os.name == "posix":
                os.killpg(proc.pid, sig)
            elif sig == signal.SIGTERM:
                proc.terminate()
            else:
                proc.kill()
        except (ProcessLookupError, PermissionError):
            pass
        try:
            wait_for_release(lambda: not alive(), f"procesová skupina {proc.pid}", timeout)
            return
        except CleanupError:
            if sig == signal.SIGKILL:
                raise


def control_command(cmd, timeout_s=60):
    """Riadiace príkazy majú limit; zlyhanie sa nesmie potichu ignorovať."""
    proc = subprocess.Popen(cmd, shell=isinstance(cmd, str), cwd=ROOT, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = proc.communicate(timeout=timeout_s)
    except BaseException:
        stop_process_group(proc)
        raise
    if proc.returncode:
        raise CleanupError(f"Príkaz {cmd!r} zlyhal ({proc.returncode}): {(err or out).strip()}")
    return out


def loaded_models(fw):
    if fw["api"] == "ollama":
        if not port_in_use(fw):
            return []
        payload = http_json(fw["base_url"].rstrip("/") + "/api/ps")
        models = payload.get("models") if isinstance(payload, dict) else None
    elif fw["name"] == "lmstudio":
        try:
            models = json.loads(control_command(["lms", "ps", "--json"]))
        except ValueError as error:
            raise CleanupError("lms ps nevrátil platný JSON; pamäť nie je overená") from error
    else:
        raise CleanupError(f"Nie je známa kontrola načítaných modelov pre {fw['name']}")
    if not isinstance(models, list):
        raise CleanupError(f"{fw['name']}: chýba zoznam načítaných modelov")
    return models


def unload_service_models(fw):
    """Ollama/LM Studio môžu držať váhy aj bez aktívnej požiadavky alebo HTTP servera."""
    models = loaded_models(fw)
    if models:
        print(f"  uvoľňujem {fw['name']}: {len(models)} model(y) z pamäte")
        if fw["api"] == "ollama":
            for model in models:
                name = model.get("name") or model.get("model")
                if not name:
                    raise CleanupError("Ollama vrátila načítaný model bez názvu")
                response = http_json(fw["base_url"].rstrip("/") + "/api/generate",
                                     {"model": name, "keep_alive": 0, "stream": False}, timeout=60)
                if not isinstance(response, dict) or response.get("done") is not True:
                    raise CleanupError(f"Ollama nepotvrdila uvoľnenie modelu {name}")
        else:
            control_command(["lms", "unload", "--all"])
        wait_for_release(lambda: not loaded_models(fw), fw["name"])


def prepare_frameworks(fws):
    """Pred prvým behom vyprázdniť vybrané služby; cudzí pretrvávajúci server neprevziať."""
    print("Kontrola pamäte pred sériou: najprv uvoľním modely vo vybraných službách.")
    for fw in fws:
        if fw.get("start_cmd") and fw.get("start_mode") != "oneshot" and port_in_use(fw):
            raise CleanupError(f"Na {fw['base_url']} už beží server {fw['name']}. "
                               "Ukonči ho pred testom; skript preberá iba svoje procesy.")
    for fw in fws:
        if fw["api"] == "ollama" or fw["name"] == "lmstudio":
            unload_service_models(fw)


def start_server(fw, run_dir, timeout_s):
    proc = None
    log_path = os.path.join(run_dir, "server.log")
    if fw.get("start_cmd") and fw.get("start_mode") == "oneshot":
        # lms load/server start riadia samostatnú službu a po úspechu skončia.
        # Vždy počkať na dokončenie načítania, aj keď HTTP server už odpovedá.
        print(f"  pripravujem službu: {fw['start_cmd']}")
        with open(log_path, "w") as log:
            setup = subprocess.Popen(fw["start_cmd"], shell=True, stdout=log, cwd=ROOT,
                                     stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = setup.wait(timeout=timeout_s)
            if code:
                raise RuntimeError(f"príprava {fw['name']} skončila s kódom {code} – pozri server.log")
        except BaseException:
            stop_server(fw, setup)
            raise
    elif fw.get("start_cmd"):
        if port_in_use(fw):
            raise CleanupError(f"Port {fw['base_url']} je obsadený; cudzí server nepreberám")
        with open(log_path, "w") as log:
            print(f"  spúšťam: {fw['start_cmd']}")
            proc = subprocess.Popen(fw["start_cmd"], shell=True, stdout=log, cwd=ROOT,
                                    stderr=subprocess.STDOUT, start_new_session=True)
    else:
        with open(log_path, "w") as log:
            log.write("# server nespúšťa tento skript (start_cmd chýba) – log je u frameworku "
                      "(Ollama: ~/.ollama/logs/server.log)\n")
        if not is_up(fw):
            input(f"  Spusti server pre {fw['name']} ({fw['base_url']}) a stlač Enter...")
    try:
        if not wait_until_up(fw, timeout_s, proc):
            if proc is not None and proc.poll() is not None:
                raise RuntimeError(f"server {fw['name']} skončil s kódom {proc.returncode} (pozri server.log)")
            raise RuntimeError(f"server {fw['name']} neodpovedá na {health_url(fw)} (pozri server.log)")
    except BaseException:
        # Pri chybe sa proc nevráti volajúcemu; nesmie tu zostať načítavať váhy na pozadí.
        stop_server(fw, proc)
        raise
    return proc


def stop_server(fw, proc):
    stop_process_group(proc)
    if fw["api"] == "ollama" or fw["name"] == "lmstudio":
        unload_service_models(fw)
    # Ollama sa vyloží cez API správneho base_url; CLI by mohlo riadiť iný daemon.
    if fw.get("stop_cmd") and fw["api"] != "ollama":
        if fw["name"] != "lmstudio" or port_in_use(fw):
            control_command(fw["stop_cmd"])
    if fw.get("start_cmd") and (fw.get("start_mode") != "oneshot" or fw["name"] == "lmstudio"):
        wait_for_release(lambda: not port_in_use(fw), f"port {fw['base_url']}")
    time.sleep(3)   # nechať systém uvoľniť pamäť
    print(f"  {fw['name']}: ukončenie a uvoľnenie modelu overené")


# ======================================================================
# Monitorovanie -> monitor.csv (jeden riadok každých `interval` s)
# ======================================================================
# Hlavička je rovnaká na všetkých platformách; čo platforma nemá, ostane prázdne.
# Pamäť v MiB. Mac: power_w = CPU+GPU+ANE z powermetrics (nie celý systém),
# gpu_* z ioreg (AGXAccelerator), teplota v °C nie je dostupná -> thermal_pressure.
# Mac proc_footprint_mb = phys_footprint procesov servera (len informatívne: nevidí váhy
# v GPU bufferoch namapovaných zo súboru, preto analyza.py na Macu berie pamäť systému
# nad kľudovým stavom). NVIDIA proc_rss_mb + proc_gpu_mem_mb (VRAM procesov servera,
# nie celej karty). gpu_energy_j = kumulatívne počítadlo NVML.
MONITOR_COLS = ["t", "power_w", "gpu_mem_mb", "gpu_alloc_mb", "gpu_util", "proc_rss_mb",
                "sys_mem_mb", "cpu_util", "temp_c", "thermal_pressure", "power_t",
                "gpu_sample_t", "sample_duration_s", "proc_footprint_mb", "proc_gpu_mem_mb",
                "gpu_energy_j"]
MIB = 2 ** 20


def _footprint_reader():
    """phys_footprint procesu cez libproc (macOS, bez sudo pre procesy používateľa)."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes, ctypes.util

        class RusageInfoV2(ctypes.Structure):
            _fields_ = ([("ri_uuid", ctypes.c_uint8 * 16)]
                        + [(n, ctypes.c_uint64) for n in (
                            "ri_user_time", "ri_system_time", "ri_pkg_idle_wkups",
                            "ri_interrupt_wkups", "ri_pageins", "ri_wired_size",
                            "ri_resident_size", "ri_phys_footprint")]
                        + [("ri_rest", ctypes.c_uint64 * 11)])
        lib = ctypes.CDLL(ctypes.util.find_library("proc") or "/usr/lib/libSystem.B.dylib",
                          use_errno=True)

        def read(pid):
            info = RusageInfoV2()
            if lib.proc_pid_rusage(int(pid), 2, ctypes.byref(info)) != 0:   # 2 = RUSAGE_INFO_V2
                raise OSError(ctypes.get_errno(), "proc_pid_rusage")
            return info.ri_phys_footprint
        return read
    except Exception:
        return None


class Monitor:
    def __init__(self, path, process_names, power, interval=0.2, sensor_interval=1.0, enabled=True):
        self.path, self.interval = path, interval
        self.sensor_interval, self.enabled = sensor_interval, enabled
        self.names = [n.lower() for n in process_names or []]
        self.latest = {}
        self.power_source = None
        self._stop = threading.Event()
        self._thread = None
        self._pm, self._pm_vals = None, {}
        self._nvml = None
        self._procs, self._procs_t = [], 0.0
        self._footprint = None
        self._nvml_energy = True
        self._gpu_t = 0.0
        self.samples = 0
        self.sample_seconds = 0.0
        self.max_sample_seconds = 0.0
        self.sensor_errors = {}
        self.psutil = None
        self._ioreg = False
        if not enabled:
            return
        try:
            import psutil
            self.psutil = psutil
            psutil.cpu_percent(None)           # prvé volanie vracia 0 – „nabije“ počítadlo
        except ImportError:
            self.psutil = None
        try:
            import pynvml
            pynvml.nvmlInit()
            self._nvml = (pynvml, pynvml.nvmlDeviceGetHandleByIndex(0))
            self.power_source = "nvml (GPU)"   # na NVIDIA je výkon k dispozícii vždy
        except Exception:
            pass
        self._ioreg = sys.platform == "darwin" and self._nvml is None
        self._footprint = _footprint_reader()
        if power and sys.platform == "darwin":
            try:
                self._start_powermetrics()
            except OSError as error:
                self.sensor_errors["powermetrics"] = str(error)
        elif power and self._nvml is None:
            print("  ⚠ --power: na tejto platforme nie je zdroj merania výkonu")

    def _start_powermetrics(self):
        cmd = ["powermetrics", "--samplers", "cpu_power,gpu_power,thermal",
               "-i", str(int(self.interval * 1000)), "--buffer-size", "1"]
        if os.geteuid() != 0:
            cmd = ["sudo", "-n"] + cmd         # heslo sa zadalo raz na začiatku (sudo -v)
        self._pm = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.power_source = "powermetrics (CPU+GPU+ANE)"
        threading.Thread(target=self._read_powermetrics, daemon=True).start()

    def _read_powermetrics(self):
        for line in self._pm.stdout:
            m = re.search(r"Combined Power.*?:\s*([\d.]+)\s*mW", line)
            if m:
                self._pm_vals = {**self._pm_vals,
                                 "power_w": round(float(m.group(1)) / 1000.0, 3),
                                 "power_t": time.time()}
            m = re.search(r"pressure level:\s*(\w+)", line, re.I)
            if m:
                self._pm_vals["thermal_pressure"] = m.group(1).lower()

    def _refresh_procs(self):
        # Aj prázdny zoznam kešovať: chýbajúci proces nesmie vyvolať sken 5×/s.
        now = time.monotonic()
        if now - self._procs_t < 2:
            return True
        self._procs_t, self._procs = now, []
        me = os.getpid()
        try:
            processes = list(self.psutil.process_iter(["name", "cmdline"]))
        except Exception as error:
            self.sensor_errors["processes"] = str(error)
            return False
        found = {}
        for p in processes:
            try:
                name = (p.info["name"] or "").lower()
                cmd = " ".join(p.info["cmdline"] or []).lower()
                if p.pid == me or "compare_frameworks" in cmd:
                    continue                   # nepočítať samotný benchmark (--only ollama...)
                if any(n in name or n in cmd for n in self.names):
                    found[p.pid] = p
                    # Potomkovia (Ollama runner, vLLM EngineCore) patria k serveru.
                    for child in p.children(recursive=True):
                        found.setdefault(child.pid, child)
            except Exception:
                continue
        self._procs = list(found.values())
        return True

    def _proc_rss_mb(self):
        if not self._refresh_procs():
            return None
        total, observed = 0, False
        for p in self._procs:
            try:
                total += p.memory_info().rss
                observed = True
            except Exception:
                pass
        return total / MIB if observed else None

    def _proc_footprint_mb(self):
        """Súčet phys_footprint procesov servera (Mac); None, ak nie je čo merať."""
        if not self._footprint or not self._procs:
            return None
        total, observed = 0, False
        for p in self._procs:
            try:
                total += self._footprint(p.pid)
                observed = True
            except OSError as error:
                if error.errno != 3:           # ESRCH: proces medzitým skončil (vypínanie servera)
                    self.sensor_errors["footprint"] = f"PID {p.pid}: {error}"
            except Exception:
                pass
        return total / MIB if observed else None

    def _proc_gpu_mem_mb(self):
        """VRAM procesov servera na GPU 0 (NVML); None, ak ju ovládač nehlási po procesoch."""
        pynvml, h = self._nvml
        pids = {p.pid for p in self._procs}
        if not pids:
            return None
        used, observed = 0, False
        for info in pynvml.nvmlDeviceGetComputeRunningProcesses(h):
            if info.pid in pids and info.usedGpuMemory is not None:
                used += info.usedGpuMemory
                observed = True
        return used / MIB if observed else None

    def _ioreg_stats(self):
        try:
            result = subprocess.run(["ioreg", "-r", "-d", "1", "-w", "0", "-c", "AGXAccelerator"],
                                    capture_output=True, text=True, timeout=2)
            if result.returncode:
                raise RuntimeError(result.stderr.strip() or f"ioreg exit {result.returncode}")
            out = result.stdout
        except Exception as error:
            self.sensor_errors["ioreg"] = str(error)
            return {}

        def val(key):
            m = re.search(rf'"{re.escape(key)}"=(\d+)', out)
            return int(m.group(1)) if m else None
        used, alloc = val("In use system memory"), val("Alloc system memory")
        return {"gpu_mem_mb": round(used / MIB, 1) if used is not None else None,
                "gpu_alloc_mb": round(alloc / MIB, 1) if alloc is not None else None,
                "gpu_util": val("Device Utilization %")}

    def _sample(self):
        row = dict.fromkeys(MONITOR_COLS)      # None -> prázdna bunka
        row["t"] = round(time.time(), 3)
        if self.psutil:
            try:
                rss = self._proc_rss_mb()
                row["proc_rss_mb"] = round(rss, 1) if rss is not None else None
                footprint = self._proc_footprint_mb()
                row["proc_footprint_mb"] = round(footprint, 1) if footprint is not None else None
                row["sys_mem_mb"] = round(self.psutil.virtual_memory().used / MIB, 1)
                row["cpu_util"] = self.psutil.cpu_percent(None)
            except Exception as error:
                self.sensor_errors["psutil"] = str(error)
        if self._nvml:
            pynvml, h = self._nvml
            for key, fn in (("power_w", lambda: pynvml.nvmlDeviceGetPowerUsage(h) / 1000.0),
                            ("gpu_mem_mb", lambda: pynvml.nvmlDeviceGetMemoryInfo(h).used / MIB),
                            ("gpu_util", lambda: pynvml.nvmlDeviceGetUtilizationRates(h).gpu),
                            ("temp_c", lambda: pynvml.nvmlDeviceGetTemperature(h, 0))):
                try:
                    row[key] = round(fn(), 3)
                except Exception:
                    pass
            if self._nvml_energy:
                try:                           # mJ od načítania ovládača; presnejšie než vzorky výkonu
                    row["gpu_energy_j"] = round(pynvml.nvmlDeviceGetTotalEnergyConsumption(h) / 1000.0, 3)
                except Exception as error:
                    self._nvml_energy = False
                    self.sensor_errors["nvml_energy"] = str(error)
            if self.psutil:
                try:
                    vram = self._proc_gpu_mem_mb()
                    row["proc_gpu_mem_mb"] = round(vram, 1) if vram is not None else None
                except Exception as error:
                    self.sensor_errors["nvml_processes"] = str(error)
            row["power_t"] = time.time() if row["power_w"] is not None else None
            row["gpu_sample_t"] = time.time()
        elif self._ioreg and time.monotonic() - self._gpu_t >= self.sensor_interval:
            self._gpu_t = time.monotonic()
            row.update(self._ioreg_stats())
            row["gpu_sample_t"] = time.time()
        pm = self._pm_vals
        if time.time() - pm.get("power_t", 0) <= max(1.0, 3 * self.interval):
            row.update(pm)
        return row

    def _loop(self, f):
        w = csv.DictWriter(f, fieldnames=MONITOR_COLS)
        next_t = time.perf_counter()
        while not self._stop.is_set():
            t0 = time.perf_counter()
            try:
                row = self._sample()
            except Exception as error:
                self.sensor_errors["collector"] = str(error)
                row = {"t": time.time()}
            row["sample_duration_s"] = round(time.perf_counter() - t0, 6)
            self.latest = {**self.latest, **{k: v for k, v in row.items() if v is not None}}
            w.writerow(row)
            f.flush()                          # pád behu neprepíše už zapísané riadky
            elapsed = time.perf_counter() - t0
            self.samples += 1
            self.sample_seconds += elapsed
            self.max_sample_seconds = max(self.max_sample_seconds, elapsed)
            next_t += self.interval
            if next_t <= time.perf_counter():
                next_t = time.perf_counter() + self.interval  # žiadne dobiehanie vzoriek v slučke
            self._stop.wait(max(0.0, next_t - time.perf_counter()))

    def start(self):
        f = open(self.path, "w", newline="")
        csv.writer(f).writerow(MONITOR_COLS)
        f.flush()
        self._file = f
        if not self.enabled:
            return
        self._thread = threading.Thread(target=self._loop, args=(f,), daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._file.close()
        if self._pm:
            if self._pm.poll() is not None:
                self.sensor_errors["powermetrics"] = f"proces skončil pred koncom merania: {self._pm.returncode}"
            self._pm.terminate()
            try:
                self._pm.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._pm.kill()
                self._pm.wait()
        if self._nvml:
            try:
                self._nvml[0].nvmlShutdown()
            except Exception:
                pass

    def diagnostics(self):
        return {"samples": self.samples, "collector_wall_s": round(self.sample_seconds, 6),
                "max_sample_wall_s": round(self.max_sample_seconds, 6),
                "sensor_errors": self.sensor_errors,
                "note": "Čas zberu vrátane čakania na OS; nie je to CPU čas ani odhad spomalenia modelu."}


# ======================================================================
# Metadáta behu (run.json)
# ======================================================================
def sh(cmd, timeout=15):
    """Spustí príkaz a vráti jeho výstup, alebo None (príkaz chýba, chyba, timeout)."""
    if not cmd:
        return None
    try:
        r = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True,
                           timeout=timeout, cwd=ROOT)   # cesty v configu sú relatívne ku koreňu
    except Exception:
        return None
    out = (r.stdout + r.stderr).strip()
    return out if r.returncode == 0 and out else None


def http_json(url, payload=None, timeout=5):
    try:
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception:
        return None


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * MIB), b""):
            h.update(chunk)
    return h.hexdigest()


HASH_CACHE = os.path.join(ROOT, "model_hashes.json")


def cached_sha256(path):
    """sha256 viacgigabajtového modelu sa počíta raz; kešuje sa podľa cesty, veľkosti a mtime."""
    st = os.stat(path)
    key = os.path.realpath(path)
    try:
        cache = json.load(open(HASH_CACHE))
    except Exception:
        cache = {}
    e = cache.get(key)
    if e and e.get("size") == st.st_size and e.get("mtime") == st.st_mtime:
        return e["sha256"]
    print(f"  počítam sha256 modelu ({st.st_size / 1e9:.1f} GB, len prvýkrát)...")
    digest = file_sha256(path)
    cache[key] = {"size": st.st_size, "mtime": st.st_mtime, "sha256": digest}
    write_json_atomic(HASH_CACHE, cache)
    return digest


def write_json_atomic(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)                      # run.json nikdy nie je napoly zapísaný


def iso(t):
    return datetime.datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")


def show_path(path):
    """Cesta relatívne ku koreňu repozitára, ak je v ňom; inak celá."""
    rel = os.path.relpath(os.path.abspath(path), ROOT)
    return path if rel.startswith("..") else rel


def slug(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(s)).strip("-") or "na"


def platform_info():
    info = {"hostname": socket.gethostname(), "os": platform.platform(),
            "python": platform.python_version(), "chip": None, "gpu": None, "vram_gb": None,
            "ram_gb": None, "driver": None, "cuda": None, "power_source": None}
    if sys.platform == "darwin":
        info["os"] = f"macOS {sh('sw_vers -productVersion')} ({platform.machine()})"
        info["chip"] = sh("sysctl -n machdep.cpu.brand_string")
        info["gpu"] = info["chip"]             # zjednotená pamäť – GPU je súčasť čipu
        mem = sh("sysctl -n hw.memsize")
        info["ram_gb"] = round(int(mem) / 2 ** 30, 1) if mem and mem.isdigit() else None
        batt = sh("pmset -g batt") or ""
        info["power_source"] = ("AC" if "AC Power" in batt else
                                "battery" if "Battery Power" in batt else None)
        m = re.search(r"(\d+)%", batt)
        info["battery_pct"] = int(m.group(1)) if m else None
    else:
        try:
            info["chip"] = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo")
                                if l.startswith("model name"))
        except Exception:
            info["chip"] = platform.processor() or None
        try:
            import psutil
            info["ram_gb"] = round(psutil.virtual_memory().total / 2 ** 30, 1)
        except ImportError:
            pass
    nv = sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits")
    if nv and "," in nv:
        name, mem, drv = [x.strip() for x in nv.splitlines()[0].split(",")[:3]]
        info.update(gpu=name, vram_gb=round(float(mem) / 1024, 1), driver=drv)
        m = re.search(r"CUDA Version:\s*([\d.]+)", sh("nvidia-smi") or "")
        info["cuda"] = m.group(1) if m else None
    return info


def platform_slug(info):
    m = re.search(r"RTX\s*(\d{4})", info.get("gpu") or "")
    if m:
        return f"rtx{m.group(1)}"
    m = re.search(r"Apple (M\d+(?: \w+)?)", info.get("chip") or "")
    if m:
        return slug(m.group(1).lower())
    return slug(info["hostname"].split(".")[0].lower())


def script_version():
    v = {"sha256": file_sha256(os.path.abspath(__file__)), "git_commit": None, "git_dirty": None}
    v["scoring_sha256"] = file_sha256(os.path.join(ROOT, "skripty", "datasety", "finqa.py"))
    v["booksql_sha256"] = file_sha256(os.path.join(ROOT, "skripty", "datasety", "booksql.py"))
    q = shlex.quote(ROOT)
    commit = sh(f"git -C {q} rev-parse HEAD")
    if commit:
        v["git_commit"] = commit
        # dirty = neuložené zmeny v kóde alebo konfigurácii (nie nové výsledky)
        v["git_dirty"] = bool(subprocess.run(f"git -C {q} status --porcelain -- skripty config",
                                             shell=True, capture_output=True, text=True).stdout.strip())
    return v


def ollama_model_blob(name):
    """Cesta ku GGUF súboru modelu v úložisku Ollamy (názov blobu = jeho sha256)."""
    home = os.path.expanduser(f"~{os.environ['SUDO_USER']}" if os.environ.get("SUDO_USER") else "~")
    root = os.environ.get("OLLAMA_MODELS") or os.path.join(home, ".ollama", "models")
    base, tag = name.rsplit(":", 1) if ":" in name.split("/")[-1] else (name, "latest")
    parts = base.split("/")
    if len(parts) == 1:
        parts = ["registry.ollama.ai", "library"] + parts
    elif len(parts) == 2:
        parts = ["registry.ollama.ai"] + parts
    try:
        layers = json.load(open(os.path.join(root, "manifests", *parts, tag)))["layers"]
    except Exception:
        return None
    for layer in layers:
        if layer.get("mediaType") == "application/vnd.ollama.image.model":
            return os.path.join(root, "blobs", layer["digest"].replace(":", "-"))
    return None


def server_details(fw):
    """Čo o sebe a modeli povie bežiaci server: verzia, súbor modelu, obsadená pamäť."""
    base = fw["base_url"].rstrip("/")
    d = {"version": None, "file": None, "sha256": None, "details": None, "memory": None,
         "revision": None, "size": None}
    if fw["api"] == "ollama":
        d["version"] = (http_json(base + "/api/version") or {}).get("version")
        show = http_json(base + "/api/show", {"model": fw["model"]}) or {}
        d["details"] = show.get("details")
        ps = http_json(base + "/api/ps") or {}
        d["memory"] = [{k: m.get(k) for k in ("name", "size", "size_vram", "context_length")}
                       for m in ps.get("models", [])] or None
        blob = ollama_model_blob(fw["model"])
        if blob and os.path.isfile(blob):
            d["file"], d["sha256"] = blob, os.path.basename(blob).split("sha256-")[-1]
    else:
        props = http_json(re.sub(r"/v1$", "", base) + "/props") or {}   # llama.cpp
        d["file"] = props.get("model_path")
        if props.get("build_info"):
            d["version"] = props["build_info"]
        if not d["file"]:
            snap = hf_snapshot(fw["model"])                             # mlx-lm a pod.
            if snap:
                d["file"], d["revision"], d["size"] = snap["path"], snap["revision"], snap["size"]
    return d


def hf_snapshot(repo_id):
    """Model stiahnutý z Hugging Face (napr. mlx-lm): priečinok v HF cache, commit
    repozitára (= presná verzia váh) a veľkosť všetkých súborov. Inak None."""
    if repo_id.count("/") != 1 or os.path.exists(repo_id):
        return None
    home = os.path.expanduser(f"~{os.environ['SUDO_USER']}" if os.environ.get("SUDO_USER") else "~")
    hub = os.environ.get("HF_HUB_CACHE") or os.path.join(
        os.environ.get("HF_HOME") or os.path.join(home, ".cache", "huggingface"), "hub")
    repo_dir = os.path.join(hub, "models--" + repo_id.replace("/", "--"))
    try:
        revision = open(os.path.join(repo_dir, "refs", "main")).read().strip()
    except OSError:
        return None
    path = os.path.join(repo_dir, "snapshots", revision)
    size = 0
    for dp, _, fs in os.walk(path):
        for f in fs:
            try:
                size += os.path.getsize(os.path.join(dp, f))   # symlinky do blobs/
            except OSError:
                pass
    return {"path": path, "revision": revision, "size": size} if os.path.isdir(path) else None


def model_already_loaded(fw):
    """Ollama beží ako služba stále – rozhoduje, či je model v /api/ps.
    Ostatné servery držia model, kým bežia – rozhoduje, či server už odpovedá."""
    if fw["api"] == "ollama":
        ps = http_json(fw["base_url"].rstrip("/") + "/api/ps") or {}
        return any(m.get("name") == fw["model"] or m.get("model") == fw["model"]
                   for m in ps.get("models", []))
    if fw.get("start_mode") == "oneshot":
        return None  # HTTP služba môže bežať bez načítaného modelu (LM Studio).
    return is_up(fw)


def dataset_info(path, data, warm_item):
    return {"name": "finqa", "split": os.path.splitext(os.path.basename(path))[0],
            "file": os.path.relpath(os.path.abspath(path), ROOT), "sha256": file_sha256(path),
            "n": len(data), "question_ids": [d.get("id") for d in data],
            "warmup_question_id": warm_item.get("id") if warm_item else None}


def load_dataset(args):
    if getattr(args, 'dataset', 'finqa') == 'booksql':
        return booksql.load_data(args.data)
    with open(args.data) as stream:
        return json.load(stream)


def select_booksql(args, data, seed=None):
    """First args.n informative BookSQL questions: in file order, or after a seeded
    shuffle of the whole file (benchmark). Returns (items, skipped counts by reason)."""
    if not args.sql_now:
        raise ValueError('BookSQL vyžaduje --sql-now YYYY-MM-DD pre opakovateľné relatívne dátumy.')
    order = random.Random(seed).sample(data, len(data)) if seed is not None else data
    return booksql.select_informative(args.database, order, args.n, args.sql_now,
                                      args.sql_timeout, args.sql_max_rows)


def prepare_booksql(args, data):
    if getattr(args, 'dataset', 'finqa') != 'booksql':
        return None
    if not args.sql_now:
        raise ValueError('BookSQL vyžaduje --sql-now YYYY-MM-DD pre opakovateľné relatívne dátumy.')
    return booksql.Task(args.database, data, args.sql_now, args.sql_timeout, args.sql_max_rows)


def chown_to_sudo_user(path):
    """Pri spustení cez sudo vrátiť súbory používateľovi (inak by patrili rootovi)."""
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if os.geteuid() != 0 or not uid:
        return
    for p in [path] + [os.path.join(dp, f) for dp, dns, fs in os.walk(path) for f in dns + fs]:
        try:
            os.chown(p, int(uid), int(gid))
        except OSError:
            pass


# ======================================================================
# Jeden beh = jeden framework × jedno opakovanie -> vlastný priečinok
# ======================================================================
def rnd(x, nd):
    return round(x, nd) if isinstance(x, (int, float)) else None


EMPTY_RESULT = {"ttft": None, "total": None, "content": "", "reasoning": "", "out_tokens": None,
                "in_tokens": None, "reasoning_tokens": None, "finish_reason": None,
                "server_timings": None, "token_source": None}
MAX_ERRORS_IN_ROW = 3


def run_one(fw, rep, data, warm_item, args, cfg, plat, script_ver, ds_info):
    client = CLIENTS[fw["api"]]
    task = getattr(args, 'booksql_task', None)
    system = booksql.SYSTEM_PROMPT if task else PROMPTS[args.prompt]
    prompt = task.prompt if task else build_prompt
    category_for = (lambda item: {'category': 'sql', 'steps': None, 'evidence': 'database'}) if task else question_category
    max_tokens = args.max_tokens or (1024 if args.prompt == "cot" else 64)
    context = cfg.get("context", 16384)
    # Príprava promptov a kategórií pred spustením monitoringu/modelu.
    prepared = [(item, [{"role": "system", "content": system},
                        {"role": "user", "content": prompt(item)}], category_for(item))
                for item in data]

    started = time.time()
    model_slug = fw.get("model_slug") or fw["model"].split("/")[-1]
    run_id = "_".join([time.strftime("%Y-%m-%d_%H%M%S", time.localtime(started)), plat["slug"],
                       slug(fw["name"]), slug(model_slug), slug(fw.get("quant") or "na"),
                       'sql' if task else args.prompt, f"r{rep}"])
    run_dir = os.path.join(args.outdir, run_id)
    os.makedirs(run_dir)                       # nikdy neprepisuje existujúci beh

    version_raw = sh(fw.get("version_cmd"))
    meta = {
        "schema_version": 2, "run_id": run_id, "started_at": iso(started), "finished_at": None,
        "script_version": script_ver, "note": args.note,
        "platform": plat,
        "framework": {"name": fw["name"], "version": None, "version_raw": version_raw,
                      "backend": fw.get("backend"), "api": fw["api"], "base_url": fw["base_url"],
                      "start_cmd": fw.get("start_cmd"), "stop_cmd": fw.get("stop_cmd"),
                      "start_mode": fw.get("start_mode", "persistent"),
                      "process_names": fw.get("process_names"), "extra_body": fw.get("extra_body") or {}},
        "model": {"id": fw["model"], "slug": model_slug, "quant": fw.get("quant"),
                  "file": fw.get("model_file"), "size_on_disk_bytes": None, "sha256": None,
                  "hf_revision": None, "details": None},
        "settings": {"context": context, "temperature": 0, "max_tokens": max_tokens,
                     "thinking": False, "prompt_variant": args.prompt, "system_prompt": system,
                     "fewshot_k": 0, "concurrency": 1, "rep": rep, "reps": args.reps,
                     "monitor_interval_s": args.interval, "power": None,
                     "idle_baseline_s": getattr(args, "idle_baseline", 0) if not args.no_monitor else 0,
                     "monitor_enabled": not args.no_monitor, "sensor_interval_s": args.sensor_interval,
                     "quiet": args.quiet, "framework_order": args.order,
                     "scoring_version": SCORING_VERSION, "primary_scoring": "strict",
                     "cost_scope": "requests_only"},
        "phases": {},
        "dataset": ds_info,
        "cold_start": {"load_time_s": None, "mem_after_load": None, "warmup_requests": 0,
                       "server_memory": None},
        "status": {"state": "running", "requests_done": 0, "error_count": 0, "error": None},
    }
    if task:
        meta['settings'].update(prompt_variant='sql', scoring_version=booksql.SCORING_VERSION,
                                primary_scoring='local_execution', cost_scope='inference_requests_only')
    run_json = os.path.join(run_dir, "run.json")
    write_json_atomic(run_json, meta)
    print(f"\n=== {fw['name']} r{rep}/{args.reps} ({fw['base_url']}, model {fw['model']}) ===")
    print(f"  priečinok: {show_path(run_dir)}")

    mon = Monitor(os.path.join(run_dir, "monitor.csv"), fw.get("process_names"), args.power,
                  args.interval, args.sensor_interval, enabled=not args.no_monitor)
    meta["settings"]["power"] = mon.power_source
    mon.start()                                # beží už počas štartu servera a načítania modelu
    idle_s = getattr(args, "idle_baseline", 0) if not args.no_monitor else 0
    req_f = open(os.path.join(run_dir, "requests.jsonl"), "w", encoding="utf-8")
    proc, state, errors_in_row, interrupted = None, "running", 0, False
    st = meta["status"]
    correct = []
    try:
        # Model už v pamäti (server po tvrdo ukončenom behu, Ollama s nevyloženým
        # modelom) -> load_time takého behu nie je cold start.
        meta["cold_start"]["model_already_loaded"] = model_already_loaded(fw)
        if idle_s > 0:
            # Kľudový stav pred štartom servera: výkon a pamäť bez modelu (baseline).
            meta["phases"]["idle_start"] = time.time()
            time.sleep(idle_s)
            meta["phases"]["idle_end"] = time.time()
        meta["phases"]["load_start"] = time.time()
        t0 = time.perf_counter()
        proc = start_server(fw, run_dir, args.startup_timeout)
        client(fw, [{"role": "user", "content": "Say OK."}], 8, context)   # = načítanie modelu
        cs = meta["cold_start"]
        cs["load_time_s"] = round(time.perf_counter() - t0, 3)
        meta["phases"]["load_end"] = time.time()
        cs["mem_after_load"] = {k: mon.latest.get(k) for k in
                                ("proc_rss_mb", "sys_mem_mb", "gpu_mem_mb", "gpu_alloc_mb",
                                 "proc_footprint_mb", "proc_gpu_mem_mb")}
        srv = server_details(fw)
        cs["server_memory"] = srv["memory"]
        meta["framework"]["version"] = srv["version"] or (version_raw.splitlines()[0] if version_raw else None)
        meta["model"]["file"] = meta["model"]["file"] or srv["file"]
        meta["model"]["sha256"], meta["model"]["details"] = srv["sha256"], srv["details"]
        meta["model"]["hf_revision"] = srv["revision"]
        if srv["size"]:
            meta["model"]["size_on_disk_bytes"] = srv["size"]
        write_json_atomic(run_json, meta)
        print(f"  pripravené za {cs['load_time_s']} s (štart + načítanie modelu)")

        # Zahrievame na otázke MIMO meranej vzorky. Keby to bola data[0], otázka 1
        # by ťažila z prefix cache (KV) a mala nereálne nízky TTFT – a každý
        # framework cachuje inak, takže by to skreslilo aj porovnanie medzi nimi.
        if args.warmup and warm_item is None:
            print("  ! dataset nemá položku mimo vzorky – zahrievanie preskočené")
        meta["phases"]["warmup_start"] = time.time()
        for _ in range(args.warmup if warm_item is not None else 0):
            client(fw, [{"role": "system", "content": system},
                        {"role": "user", "content": prompt(warm_item)}], max_tokens, context)
            cs["warmup_requests"] += 1
        meta["phases"]["warmup_end"] = time.time()
        write_json_atomic(run_json, meta)

        for i, (item, msgs, category) in enumerate(prepared, 1):
            if proc is not None and proc.poll() is not None:
                raise RuntimeError(f"server skončil počas behu (kód {proc.returncode}) – pozri server.log")
            t_start = time.time()
            request_clock = time.perf_counter()
            try:
                r, err = client(fw, msgs, max_tokens, context), None
            except Exception as e:
                r, err = EMPTY_RESULT, f"{type(e).__name__}: {e}"
                r = {**r, "total": time.perf_counter() - request_clock}
            t_end = time.time()
            gold = item['query'] if task else item["qa"].get("exe_ans")
            scoring = booksql.pending_score(r['content']) if task else evaluate(r["content"], gold, args.prompt)
            pred = scoring["parsed_answer"] if not err else None
            ok = scoring["correct_strict"] if not err else None
            row = {"run_id": run_id, "idx": i, "question_id": item.get("id"), **category,
                   "t_start": round(t_start, 3), "t_end": round(t_end, 3),
                   "ttft_s": rnd(r["ttft"], 4), "total_s": rnd(r["total"], 4),
                   "in_tokens": r["in_tokens"], "out_tokens": r["out_tokens"],
                   "reasoning_tokens": r["reasoning_tokens"], "reasoning_chars": len(r["reasoning"]),
                   "finish_reason": r["finish_reason"], "token_source": r["token_source"],
                   "server_timings": r["server_timings"],
                   "raw_response": r["content"], "reasoning": r["reasoning"] or None,
                   "parsed_answer": pred, "gold_answer": gold, "correct": ok,
                   **scoring,
                   "format_ok": scoring["format_ok"] if not err else None,
                   "error": err}
            req_f.write(json.dumps(row, ensure_ascii=False) + "\n")
            req_f.flush()                      # riadok je na disku skôr, než príde ďalšia otázka
            st["requests_done"] = i
            if err:
                st["error_count"] += 1
            else:
                correct.append(ok)
            errors_in_row = errors_in_row + 1 if err else 0
            mark = "!" if err else ("?" if task else "✓" if ok else "✗")
            cut = " ✂ orezané (max_tokens)" if r["finish_reason"] == "length" else ""
            if not args.quiet:
                print(f"  [{i}/{len(data)}] {mark} gold={gold} pred={pred} | TTFT {row['ttft_s']} s | "
                      f"{row['out_tokens']} tok | {row['total_s']} s{cut}" + (f" | CHYBA: {err}" if err else ""))
            if errors_in_row >= MAX_ERRORS_IN_ROW:
                raise RuntimeError(f"{MAX_ERRORS_IN_ROW} chyby po sebe – beh ukončený (posledná: {err})")
        state = "completed"
    except KeyboardInterrupt:
        state, st["error"], interrupted = "aborted", "prerušené používateľom (Ctrl+C)", True
    except Exception as e:
        state, st["error"] = "failed", f"{type(e).__name__}: {e}"
    finally:
        meta["phases"]["unload_start"] = time.time()
        try:
            stop_server(fw, proc)
            meta["cleanup"] = {"state": "verified", "error": None}
        except Exception as error:
            message = f"Uvoľnenie modelu zlyhalo: {type(error).__name__}: {error}"
            meta["cleanup"] = {"state": "failed", "error": message}
            state = "failed"
            st["error"] = "; ".join(filter(None, [st["error"], message]))
        finally:
            meta["phases"]["unload_end"] = time.time()
            mon.stop()
            req_f.close()

    # Hash až po vypnutí servera, aby neovplyvnil merania (počíta sa len prvýkrát).
    mf = meta["model"]["file"]
    if mf and os.path.isfile(mf):
        meta["model"]["size_on_disk_bytes"] = os.path.getsize(mf)
        if not meta["model"]["sha256"] and not interrupted:
            try:
                meta["model"]["sha256"] = cached_sha256(mf)
            except (OSError, KeyboardInterrupt):
                pass
    st["state"] = state
    if task and not interrupted and meta['cleanup']['state'] == 'verified':
        try:
            scores = booksql.score_run(task, run_dir)
            correct = [score['correct_strict'] for score in scores]
            meta['evaluation'] = {'state': 'completed', 'file': 'evaluation.json'}
        except Exception as error:
            state = st['state'] = 'failed'
            st['error'] = f'Vyhodnotenie SQL zlyhalo: {error}'
            meta['evaluation'] = {'state': 'failed', 'error': str(error)}
    meta["monitor_diagnostics"] = mon.diagnostics()
    meta["finished_at"] = iso(time.time())
    write_json_atomic(run_json, meta)
    chown_to_sudo_user(run_dir)

    n_ok = sum(1 for c in correct if c)
    label = 'SQL execution' if task else 'striktne'
    print(f"  → {state}: {n_ok}/{st['requests_done']} {label} správne, chýb {st['error_count']}"
          + (f" | {st['error']}" if st["error"] else ""))
    if interrupted:
        raise KeyboardInterrupt
    return {"framework": fw["name"], "rep": rep, "state": state, "correct": n_ok,
            "answered": len(correct), "attempted": st['requests_done'],
            "cleanup_failed": meta["cleanup"]["state"] != "verified",
            "errors": st["error_count"], "run_id": run_id}


def keep_sudo_alive(stop):
    """sudo -v platí ~5 min; powermetrics sa spúšťa pri každom behu, preto ho obnovujeme."""
    while not stop.wait(60):
        subprocess.run(["sudo", "-n", "-v"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def default_config_path():
    name = "frameworks_mac.json" if sys.platform == "darwin" else "frameworks_linux.json"
    return os.path.join(ROOT, "config", name)


# ======================================================================
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--init", action="store_true", help="vytvoriť konfiguráciu (--config) a skončiť")
    ap.add_argument("--config", default=default_config_path(),
                    help="predvolene config/frameworks_mac.json na Macu, inak frameworks_linux.json")
    ap.add_argument('--dataset', choices=['finqa', 'booksql'], default='finqa')
    ap.add_argument("--data", default=None)
    ap.add_argument('--database', default=os.path.join(ROOT, 'data/booksql/raw/BookSQL/accounting.sqlite'))
    ap.add_argument('--sql-now', help='pevný referenčný dátum YYYY-MM-DD (BookSQL)')
    ap.add_argument('--sql-timeout', type=float, default=5.0)
    ap.add_argument('--sql-max-rows', type=int, default=10000)
    ap.add_argument('--validate-only', action='store_true', help='overiť dáta/SQL bez spustenia modelov')
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--reps", type=int, default=3, help="opakovania; každé so samostatným štartom servera")
    ap.add_argument("--warmup", type=int, default=1, help="zahrievacie otázky (nezapočítavajú sa)")
    ap.add_argument("--prompt", choices=["answer", "cot"], default="cot")
    ap.add_argument("--max_tokens", type=int, default=None)
    ap.add_argument("--only", default=None, help="napr. llama.cpp,ollama")
    ap.add_argument("--power", action="store_true", help="merať energiu (Mac: powermetrics cez sudo)")
    ap.add_argument("--interval", type=float, default=0.2, help="perióda monitoringu v s")
    ap.add_argument("--sensor_interval", type=float, default=1.0, help="perióda drahšieho ioreg na Macu v s")
    ap.add_argument("--no-monitor", action="store_true", help="vypnúť senzory pre kontrolný beh réžie")
    ap.add_argument("--idle_baseline", type=float, default=5.0,
                    help="s merania kľudového stavu pred štartom servera (baseline výkonu a pamäte)")
    ap.add_argument("--quiet", action="store_true", help="nevypisovať jednotlivé otázky; JSONL sa stále flushuje")
    ap.add_argument("--order", choices=["rotate", "fixed"], default="rotate",
                    help="poradie frameworkov medzi opakovaniami")
    ap.add_argument("--sample", help="JSON zoznam pevných question_id; n sa potom nepoužije")
    ap.add_argument("--startup_timeout", type=int, default=600, help="s na štart servera (vrátane sťahovania)")
    ap.add_argument("--platform", default=None, help="názov platformy v názve behu (inak z configu / automaticky)")
    ap.add_argument("--note", default=None, help="poznámka k behu (uloží sa do run.json)")
    ap.add_argument("--outdir", default=os.path.join(ROOT, "vysledky"), help="kam ukladať priečinky behov")
    args = ap.parse_args()
    args.data = args.data or os.path.join(ROOT, 'data/booksql/raw/BookSQL/val.json' if args.dataset == 'booksql' else 'data/finqa/test.json')
    if args.dataset == 'booksql':
        args.prompt = 'answer'
        if args.max_tokens is None:
            args.max_tokens = 2048
    if (args.n < 1 or args.reps < 1 or args.warmup < 0
            or not all(math.isfinite(v) and v >= .05 for v in (args.interval, args.sensor_interval))):
        ap.error("n/reps musia byť kladné, warmup nezáporné a intervaly aspoň 0.05 s")
    if args.max_tokens is not None and args.max_tokens < 1:
        ap.error("max_tokens musí byť kladné")
    if args.no_monitor and args.power:
        ap.error("--no-monitor a --power sa nedajú kombinovať")

    if args.init:
        if os.path.exists(args.config):
            print(f"{args.config} už existuje – nemením ho.")
        else:
            json.dump(DEFAULT_CONFIG, open(args.config, "w"), indent=2, ensure_ascii=False)
            print(f"Vytvorený {args.config} – uprav modely/príkazy a spusti bez --init.")
        return

    cfg = DEFAULT_CONFIG
    if os.path.exists(args.config):
        with open(args.config) as f:
            cfg = json.load(f)
    fws = [f for f in cfg["frameworks"] if f.get("enabled", True)]
    if args.only:
        wanted = {x.strip() for x in args.only.split(",")}
        fws = [f for f in cfg["frameworks"] if f["name"] in wanted]
    if not fws:
        sys.exit("Žiadny framework na test (skontroluj enabled / --only).")

    try:
        _full = load_dataset(args)
    except (OSError, ValueError) as error:
        ap.error(str(error))
    data = _full[: args.n]
    selection = None
    if args.sample:
        with open(args.sample) as f:
            ids = json.load(f)
        index = {item["id"]: item for item in _full}
        if not isinstance(ids, list) or not ids or any(not isinstance(q, str) for q in ids):
            ap.error("sample musí byť neprázdny JSON zoznam ID")
        if len(set(ids)) != len(ids) or any(q not in index for q in ids):
            ap.error("sample obsahuje duplicitné alebo neznáme ID")
        data = [index[q] for q in ids]
    if not data:
        ap.error("dataset je prázdny")
    if args.dataset == 'booksql' and not args.sample:
        if args.n > len(_full):
            ap.error(f'Dataset má iba {len(_full)} otázok, požadovaných {args.n}.')
        try:
            data, skipped = select_booksql(args, _full)
        except (OSError, ValueError, booksql.sqlite3.Error) as error:
            ap.error(str(error))
        selection = {'filter': booksql.SAMPLE_FILTER, 'order': 'file_order', 'skipped': skipped}
    selected = {item["id"] for item in data}
    warm_item = next((item for item in _full if item["id"] not in selected), None)
    ds_info = dataset_info(args.data, data, warm_item)
    try:
        args.booksql_task = prepare_booksql(args, data)
    except (OSError, ValueError, booksql.sqlite3.Error) as error:
        ap.error(str(error))
    if args.booksql_task:
        ds_info.update(name='booksql', database=args.booksql_task.metadata)
        if selection:
            ds_info['selection'] = selection
    if args.validate_only:
        print(f'Dataset {ds_info["name"]}: overených {len(data)} otázok, SHA-256 {ds_info["sha256"]}')
        if args.booksql_task:
            empty = sum(not rows for rows in args.booksql_task.gold.values())
            nulls = sum(bool(rows) and all(v is None for r in rows for v in r)
                        for rows in args.booksql_task.gold.values())
            print(f'Referenčný dátum: {args.sql_now}; prázdnych výsledkov: {empty}/{len(data)}; iba NULL: {nulls}')
            task = args.booksql_task
            print('Normalizácia literálov: ' + ('áno (všetky texty v DB sú malými písmenami)'
                                                if task.normalise else 'nie (DB obsahuje veľké písmená)'))
            if selection:
                print(f'Vynechané neinformatívne referencie pred výberom: {selection["skipped"] or "žiadne"}')
        return 0
    os.makedirs(args.outdir, exist_ok=True)
    plat = platform_info()
    plat["slug"] = args.platform or cfg.get("platform") or platform_slug(plat)
    script_ver = script_version()
    if script_ver["git_dirty"]:
        print("⚠ skripty/ alebo config/ majú necommitnuté zmeny – beh nebude presne reprodukovateľný")

    sudo_stop = threading.Event()
    if args.power and sys.platform == "darwin" and os.geteuid() != 0:
        print("powermetrics potrebuje sudo – zadaj heslo (raz na celý beh):")
        if subprocess.run(["sudo", "-v"]).returncode != 0:
            sys.exit("sudo zlyhalo – spusti bez --power alebo zadaj správne heslo.")
        threading.Thread(target=keep_sudo_alive, args=(sudo_stop,), daemon=True).start()

    print(f"Platforma: {plat['slug']} ({plat.get('chip')}, {plat.get('ram_gb')} GB) | "
          f"frameworky: {', '.join(f['name'] for f in fws)} | otázok: {len(data)} | "
          f"opakovaní: {args.reps} | prompt: {args.prompt}")

    results = []
    unavailable = set()
    interrupted = False
    lifecycle_failed = False
    try:
        prepare_frameworks(fws)
        for rep in range(1, args.reps + 1):
            offset = (rep - 1) % len(fws) if args.order == "rotate" else 0
            for fw in fws[offset:] + fws[:offset]:
                if fw["name"] in unavailable:
                    continue
                res = run_one(fw, rep, data, warm_item, args, cfg, plat, script_ver, ds_info)
                results.append(res)
                if res["cleanup_failed"]:
                    raise CleanupError(f"{fw['name']}: model sa nepodarilo preukázateľne uvoľniť; "
                                       "ďalší framework sa nespustí")
                if res["state"] == "failed" and res["answered"] == 0:
                    print(f"  ✗ {fw['name']}: ďalšie opakovania preskakujem")
                    unavailable.add(fw["name"])
    except KeyboardInterrupt:
        interrupted = True
        print("\nPrerušené – rozpracovaný beh je uložený so stavom 'aborted'.")
    except Exception as error:
        lifecycle_failed = True
        print(f"\nMeranie zastavené: {error}")
    finally:
        sudo_stop.set()

    if results:
        print("\nBehy (metriky počíta analyza.py):")
        for r in results:
            acc = f"{r['correct']}/{r['attempted']}" if r["attempted"] else "–"
            print(f"  {r['framework']:<10} r{r['rep']}  {r['state']:<9}  správne {acc:<6}  "
                  f"chýb {r['errors']}  {r['run_id']}")
        print(f"\nVýsledky: {show_path(args.outdir)}/")
    if interrupted:
        return 130
    return int(lifecycle_failed or any(r["state"] != "completed" or r["errors"] for r in results))


if __name__ == "__main__":
    sys.exit(main())
