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
import subprocess, sys, threading, time
import urllib.request, urllib.error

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
                 "platform=null -> zistí sa automaticky (napr. m5, rtx5080). "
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
            "model": "gemma-4-e4b-it",
            "model_slug": "gemma4-e4b",
            "quant": "Q4_K_M",
            "start_cmd": "lms server start && lms load gemma-4-e4b-it --context-length 16384 -y",
            "stop_cmd": "lms unload --all; lms server stop",
            "version_cmd": "lms version",
            "process_names": ["LM Studio", "lms"],
            "extra_body": {}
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
        "(no units, no % sign, no explanation), or 'yes'/'no' if asked."
    ),
    "cot": (
        "You are a financial analyst. Answer the question using the report excerpt "
        "and the table. Briefly show the calculation step by step. On the last line "
        "write exactly 'Final answer: X' where X is a single number (no units, "
        "no % sign) or 'yes'/'no'."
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


def parse_number(text):
    t = text.strip().lower()
    idx = t.rfind("final answer")
    if idx != -1:
        t = t[idx + len("final answer"):].lstrip(" :*")
    t = t.replace("$", "").replace("*", "").strip()
    if re.match(r"yes\b", t):
        return "yes"
    if re.match(r"no\b", t):
        return "no"
    nums = re.findall(r"-?\d[\d,]*\.?\d*|-?\.\d+", t)
    if not nums:
        return None
    try:
        return float(nums[0].replace(",", ""))
    except ValueError:
        return None


def is_correct(pred, gold):
    if pred is None:
        return False
    if isinstance(gold, str) or isinstance(pred, str):
        return str(pred) == str(gold).strip().lower()
    for cand in (gold, gold * 100, gold / 100):
        tol = 0.01 * abs(cand) if cand != 0 else 1e-6
        if abs(pred - cand) <= tol:
            return True
    return False


_BARE_ANSWER = re.compile(r"^\$?\s*-?(\d[\d,]*\.?\d*|\.\d+)\s*%?\.?$|^(yes|no)\.?$")


def format_ok(text, prompt_variant):
    """Odpovedal model v požadovanom tvare? cot: riadok 'Final answer: X';
    answer: iba číslo alebo yes/no. Nezávisí od správnosti."""
    t = text.strip().lower().replace("*", "")
    if prompt_variant == "cot":
        idx = t.rfind("final answer")
        return idx != -1 and parse_number(t[idx:]) is not None
    return bool(_BARE_ANSWER.match(t))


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
    ttft, content, reasoning, chunks = None, [], [], 0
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
                    chunks += 1
                    if ttft is None:
                        ttft = time.perf_counter() - t0
                content.append(txt)
                reasoning.append(rs)
    total = time.perf_counter() - t0
    out_tok = (usage or {}).get("completion_tokens") or (timings or {}).get("predicted_n") or chunks
    in_tok = (usage or {}).get("prompt_tokens") or (timings or {}).get("prompt_n")
    details = (usage or {}).get("completion_tokens_details") or {}
    return {"ttft": ttft, "total": total, "content": "".join(content),
            "reasoning": "".join(reasoning), "out_tokens": out_tok, "in_tokens": in_tok,
            "reasoning_tokens": details.get("reasoning_tokens"), "finish_reason": finish,
            "server_timings": timings,
            "token_source": "usage" if usage else ("timings" if timings else "chunks")}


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
            msg = ch.get("message") or {}
            txt, rs = msg.get("content") or "", msg.get("thinking") or ""
            if (txt or rs) and ttft is None:
                ttft = time.perf_counter() - t0
            content.append(txt)
            reasoning.append(rs)
            if ch.get("done"):
                final = ch
                break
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


def start_server(fw, run_dir, timeout_s):
    proc = None
    log_path = os.path.join(run_dir, "server.log")
    if fw.get("start_cmd"):
        if is_up(fw):
            print(f"  ⚠ na {fw['base_url']} už niečo beží – použijem to (skontroluj, či je to správny server)")
            with open(log_path, "w") as log:
                log.write("# server už bežal pred štartom behu – výstup nie je k dispozícii\n")
        else:
            log = open(log_path, "w")
            print(f"  spúšťam: {fw['start_cmd']}")
            proc = subprocess.Popen(fw["start_cmd"], shell=True, stdout=log, cwd=ROOT,
                                    stderr=subprocess.STDOUT, start_new_session=True)
    else:
        with open(log_path, "w") as log:
            log.write("# server nespúšťa tento skript (start_cmd chýba) – log je u frameworku "
                      "(Ollama: ~/.ollama/logs/server.log)\n")
        if not is_up(fw):
            input(f"  Spusti server pre {fw['name']} ({fw['base_url']}) a stlač Enter...")
    if not wait_until_up(fw, timeout_s, proc):
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"server {fw['name']} skončil s kódom {proc.returncode} (pozri server.log)")
        raise RuntimeError(f"server {fw['name']} neodpovedá na {health_url(fw)} (pozri server.log)")
    return proc


def stop_server(fw, proc):
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=20)
        except Exception:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                pass
    if fw.get("stop_cmd"):
        subprocess.run(fw["stop_cmd"], shell=True, stdout=subprocess.DEVNULL, cwd=ROOT,
                       stderr=subprocess.DEVNULL)
    time.sleep(3)   # nechať systém uvoľniť pamäť


# ======================================================================
# Monitorovanie -> monitor.csv (jeden riadok každých `interval` s)
# ======================================================================
# Hlavička je rovnaká na všetkých platformách; čo platforma nemá, ostane prázdne.
# Pamäť v MiB. Mac: power_w = CPU+GPU+ANE z powermetrics (nie celý systém),
# gpu_* z ioreg (AGXAccelerator), teplota v °C nie je dostupná -> thermal_pressure.
MONITOR_COLS = ["t", "power_w", "gpu_mem_mb", "gpu_alloc_mb", "gpu_util", "proc_rss_mb",
                "sys_mem_mb", "cpu_util", "temp_c", "thermal_pressure"]
MIB = 2 ** 20


class Monitor:
    def __init__(self, path, process_names, power, interval=0.2):
        self.path, self.interval = path, interval
        self.names = [n.lower() for n in process_names or []]
        self.latest = {}
        self.power_source = None
        self._stop = threading.Event()
        self._thread = None
        self._pm, self._pm_vals = None, {}
        self._nvml = None
        self._procs, self._procs_t = [], 0.0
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
        if power and sys.platform == "darwin":
            self._start_powermetrics()
        elif power and self._nvml is None:
            print("  ⚠ --power: na tejto platforme nie je zdroj merania výkonu")

    def _start_powermetrics(self):
        cmd = ["powermetrics", "--samplers", "cpu_power,gpu_power,thermal",
               "-i", str(int(self.interval * 1000))]
        if os.geteuid() != 0:
            cmd = ["sudo", "-n"] + cmd         # heslo sa zadalo raz na začiatku (sudo -v)
        self._pm = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.power_source = "powermetrics (CPU+GPU+ANE)"
        threading.Thread(target=self._read_powermetrics, daemon=True).start()

    def _read_powermetrics(self):
        for line in self._pm.stdout:
            m = re.search(r"Combined Power.*?:\s*([\d.]+)\s*mW", line)
            if m:
                self._pm_vals["power_w"] = round(float(m.group(1)) / 1000.0, 3)
            m = re.search(r"pressure level:\s*(\w+)", line, re.I)
            if m:
                self._pm_vals["thermal_pressure"] = m.group(1).lower()

    def _proc_rss_mb(self):
        # Zoznam procesov sa obnovuje každé 2 s (prehľadanie všetkých trvá ~20 ms),
        # kým sa server neobjaví, tak pri každej vzorke – inak by chýbal štart.
        now = time.time()
        if not self._procs or now - self._procs_t > 2:
            self._procs_t, self._procs = now, []
            me = os.getpid()
            for p in self.psutil.process_iter(["name", "cmdline"]):
                try:
                    name = (p.info["name"] or "").lower()
                    cmd = " ".join(p.info["cmdline"] or []).lower()
                    if p.pid == me or "compare_frameworks" in cmd:
                        continue               # nepočítať samotný benchmark (--only ollama...)
                    if any(n in name or n in cmd for n in self.names):
                        self._procs.append(p)
                except Exception:
                    continue
        total = 0
        for p in self._procs:
            try:
                total += p.memory_info().rss
            except Exception:
                pass
        return total / MIB

    def _ioreg_stats(self):
        try:
            out = subprocess.run(["ioreg", "-r", "-d", "1", "-w", "0", "-c", "AGXAccelerator"],
                                 capture_output=True, text=True, timeout=2).stdout
        except Exception:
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
            row["proc_rss_mb"] = round(self._proc_rss_mb(), 1)
            row["sys_mem_mb"] = round(self.psutil.virtual_memory().used / MIB, 1)
            row["cpu_util"] = self.psutil.cpu_percent(None)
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
        elif self._ioreg:
            row.update(self._ioreg_stats())
        row.update(self._pm_vals)
        return row

    def _loop(self, f):
        w = csv.DictWriter(f, fieldnames=MONITOR_COLS)
        next_t = time.perf_counter()
        while not self._stop.is_set():
            row = self._sample()
            self.latest = row
            w.writerow(row)
            f.flush()                          # pád behu neprepíše už zapísané riadky
            next_t += self.interval
            self._stop.wait(max(0.0, next_t - time.perf_counter()))

    def start(self):
        f = open(self.path, "w", newline="")
        csv.writer(f).writerow(MONITOR_COLS)
        f.flush()
        self._file = f
        self._thread = threading.Thread(target=self._loop, args=(f,), daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._file.close()
        if self._pm:
            self._pm.terminate()
        if self._nvml:
            try:
                self._nvml[0].nvmlShutdown()
            except Exception:
                pass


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
    return is_up(fw)


def dataset_info(path, data, warm_item):
    return {"name": "finqa", "split": os.path.splitext(os.path.basename(path))[0],
            "file": os.path.relpath(os.path.abspath(path), ROOT), "sha256": file_sha256(path),
            "n": len(data), "question_ids": [d.get("id") for d in data],
            "warmup_question_id": warm_item.get("id") if warm_item else None}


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
    system = PROMPTS[args.prompt]
    max_tokens = args.max_tokens or (1024 if args.prompt == "cot" else 64)
    context = cfg.get("context", 16384)

    started = time.time()
    model_slug = fw.get("model_slug") or fw["model"].split("/")[-1]
    run_id = "_".join([time.strftime("%Y-%m-%d_%H%M%S", time.localtime(started)), plat["slug"],
                       slug(fw["name"]), slug(model_slug), slug(fw.get("quant") or "na"),
                       args.prompt, f"r{rep}"])
    run_dir = os.path.join(args.outdir, run_id)
    os.makedirs(run_dir)                       # nikdy neprepisuje existujúci beh

    version_raw = sh(fw.get("version_cmd"))
    meta = {
        "run_id": run_id, "started_at": iso(started), "finished_at": None,
        "script_version": script_ver, "note": args.note,
        "platform": plat,
        "framework": {"name": fw["name"], "version": None, "version_raw": version_raw,
                      "backend": fw.get("backend"), "api": fw["api"], "base_url": fw["base_url"],
                      "start_cmd": fw.get("start_cmd"), "stop_cmd": fw.get("stop_cmd"),
                      "process_names": fw.get("process_names"), "extra_body": fw.get("extra_body") or {}},
        "model": {"id": fw["model"], "slug": model_slug, "quant": fw.get("quant"),
                  "file": fw.get("model_file"), "size_on_disk_bytes": None, "sha256": None,
                  "hf_revision": None, "details": None},
        "settings": {"context": context, "temperature": 0, "max_tokens": max_tokens,
                     "thinking": False, "prompt_variant": args.prompt, "system_prompt": system,
                     "fewshot_k": 0, "concurrency": 1, "rep": rep, "reps": args.reps,
                     "monitor_interval_s": args.interval, "power": None},
        "dataset": ds_info,
        "cold_start": {"load_time_s": None, "mem_after_load": None, "warmup_requests": 0,
                       "server_memory": None},
        "status": {"state": "running", "requests_done": 0, "error_count": 0, "error": None},
    }
    run_json = os.path.join(run_dir, "run.json")
    write_json_atomic(run_json, meta)
    print(f"\n=== {fw['name']} r{rep}/{args.reps} ({fw['base_url']}, model {fw['model']}) ===")
    print(f"  priečinok: {show_path(run_dir)}")

    mon = Monitor(os.path.join(run_dir, "monitor.csv"), fw.get("process_names"), args.power, args.interval)
    meta["settings"]["power"] = mon.power_source
    mon.start()                                # beží už počas štartu servera a načítania modelu
    req_f = open(os.path.join(run_dir, "requests.jsonl"), "w", encoding="utf-8")
    proc, state, errors_in_row, interrupted = None, "running", 0, False
    st = meta["status"]
    correct = []
    try:
        # Model už v pamäti (server po tvrdo ukončenom behu, Ollama s nevyloženým
        # modelom) -> load_time takého behu nie je cold start.
        meta["cold_start"]["model_already_loaded"] = model_already_loaded(fw)
        t0 = time.perf_counter()
        proc = start_server(fw, run_dir, args.startup_timeout)
        client(fw, [{"role": "user", "content": "Say OK."}], 8, context)   # = načítanie modelu
        cs = meta["cold_start"]
        cs["load_time_s"] = round(time.perf_counter() - t0, 3)
        cs["mem_after_load"] = {k: mon.latest.get(k) for k in
                                ("proc_rss_mb", "sys_mem_mb", "gpu_mem_mb", "gpu_alloc_mb")}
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
        for _ in range(args.warmup if warm_item is not None else 0):
            client(fw, [{"role": "system", "content": system},
                        {"role": "user", "content": build_prompt(warm_item)}], max_tokens, context)
            cs["warmup_requests"] += 1

        for i, item in enumerate(data, 1):
            if proc is not None and proc.poll() is not None:
                raise RuntimeError(f"server skončil počas behu (kód {proc.returncode}) – pozri server.log")
            msgs = [{"role": "system", "content": system},
                    {"role": "user", "content": build_prompt(item)}]
            t_start = time.time()
            try:
                r, err = client(fw, msgs, max_tokens, context), None
            except Exception as e:
                r, err = EMPTY_RESULT, f"{type(e).__name__}: {e}"
            t_end = time.time()
            gold = item["qa"].get("exe_ans")
            pred = parse_number(r["content"]) if not err else None
            ok = is_correct(pred, gold) if not err else None
            row = {"run_id": run_id, "idx": i, "question_id": item.get("id"), **question_category(item),
                   "t_start": round(t_start, 3), "t_end": round(t_end, 3),
                   "ttft_s": rnd(r["ttft"], 4), "total_s": rnd(r["total"], 4),
                   "in_tokens": r["in_tokens"], "out_tokens": r["out_tokens"],
                   "reasoning_tokens": r["reasoning_tokens"], "reasoning_chars": len(r["reasoning"]),
                   "finish_reason": r["finish_reason"], "token_source": r["token_source"],
                   "server_timings": r["server_timings"],
                   "raw_response": r["content"], "reasoning": r["reasoning"] or None,
                   "parsed_answer": pred, "gold_answer": gold, "correct": ok,
                   "format_ok": format_ok(r["content"], args.prompt) if not err else None,
                   "error": err}
            req_f.write(json.dumps(row, ensure_ascii=False) + "\n")
            req_f.flush()                      # riadok je na disku skôr, než príde ďalšia otázka
            st["requests_done"] = i
            if err:
                st["error_count"] += 1
            else:
                correct.append(ok)
            errors_in_row = errors_in_row + 1 if err else 0
            mark = "!" if err else ("✓" if ok else "✗")
            cut = " ✂ orezané (max_tokens)" if r["finish_reason"] == "length" else ""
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
        try:
            stop_server(fw, proc)
        finally:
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
    meta["finished_at"] = iso(time.time())
    write_json_atomic(run_json, meta)
    chown_to_sudo_user(run_dir)

    n_ok = sum(1 for c in correct if c)
    print(f"  → {state}: {n_ok}/{len(correct)} správne, chýb {st['error_count']}"
          + (f" | {st['error']}" if st["error"] else ""))
    if interrupted:
        raise KeyboardInterrupt
    return {"framework": fw["name"], "rep": rep, "state": state, "correct": n_ok,
            "answered": len(correct), "errors": st["error_count"], "run_id": run_id}


def keep_sudo_alive(stop):
    """sudo -v platí ~5 min; powermetrics sa spúšťa pri každom behu, preto ho obnovujeme."""
    while not stop.wait(60):
        subprocess.run(["sudo", "-n", "-v"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def default_config_path():
    name = "frameworks_mac.json" if sys.platform == "darwin" else "frameworks_pc.json"
    return os.path.join(ROOT, "config", name)


# ======================================================================
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--init", action="store_true", help="vytvoriť konfiguráciu (--config) a skončiť")
    ap.add_argument("--config", default=default_config_path(),
                    help="predvolene config/frameworks_mac.json na Macu, inak frameworks_pc.json")
    ap.add_argument("--data", default=os.path.join(ROOT, "data", "finqa", "test.json"))
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--reps", type=int, default=3, help="opakovania; každé so samostatným štartom servera")
    ap.add_argument("--warmup", type=int, default=1, help="zahrievacie otázky (nezapočítavajú sa)")
    ap.add_argument("--prompt", choices=["answer", "cot"], default="cot")
    ap.add_argument("--max_tokens", type=int, default=None)
    ap.add_argument("--only", default=None, help="napr. llama.cpp,ollama")
    ap.add_argument("--power", action="store_true", help="merať energiu (Mac: powermetrics cez sudo)")
    ap.add_argument("--interval", type=float, default=0.2, help="perióda monitoringu v s")
    ap.add_argument("--startup_timeout", type=int, default=600, help="s na štart servera (vrátane sťahovania)")
    ap.add_argument("--platform", default=None, help="názov platformy v názve behu (inak z configu / automaticky)")
    ap.add_argument("--note", default=None, help="poznámka k behu (uloží sa do run.json)")
    ap.add_argument("--outdir", default=os.path.join(ROOT, "vysledky"), help="kam ukladať priečinky behov")
    args = ap.parse_args()

    if args.init:
        if os.path.exists(args.config):
            print(f"{args.config} už existuje – nemením ho.")
        else:
            json.dump(DEFAULT_CONFIG, open(args.config, "w"), indent=2, ensure_ascii=False)
            print(f"Vytvorený {args.config} – uprav modely/príkazy a spusti bez --init.")
        return

    cfg = json.load(open(args.config)) if os.path.exists(args.config) else DEFAULT_CONFIG
    fws = [f for f in cfg["frameworks"] if f.get("enabled", True)]
    if args.only:
        wanted = {x.strip() for x in args.only.split(",")}
        fws = [f for f in cfg["frameworks"] if f["name"] in wanted]
    if not fws:
        sys.exit("Žiadny framework na test (skontroluj enabled / --only).")

    _full = json.load(open(args.data))
    data = _full[: args.n]
    warm_item = _full[args.n] if len(_full) > args.n else None   # mimo meranej vzorky
    os.makedirs(args.outdir, exist_ok=True)

    plat = platform_info()
    plat["slug"] = args.platform or cfg.get("platform") or platform_slug(plat)
    script_ver = script_version()
    ds_info = dataset_info(args.data, data, warm_item)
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
    try:
        for fw in fws:
            for rep in range(1, args.reps + 1):
                res = run_one(fw, rep, data, warm_item, args, cfg, plat, script_ver, ds_info)
                results.append(res)
                if res["state"] == "failed" and res["answered"] == 0:
                    print(f"  ✗ {fw['name']}: ďalšie opakovania preskakujem")
                    break
    except KeyboardInterrupt:
        print("\nPrerušené – rozpracovaný beh je uložený so stavom 'aborted'.")
    finally:
        sudo_stop.set()

    if results:
        print("\nBehy (metriky počíta analyza.py):")
        for r in results:
            acc = f"{r['correct']}/{r['answered']}" if r["answered"] else "–"
            print(f"  {r['framework']:<10} r{r['rep']}  {r['state']:<9}  správne {acc:<6}  "
                  f"chýb {r['errors']}  {r['run_id']}")
        print(f"\nVýsledky: {show_path(args.outdir)}/")


if __name__ == "__main__":
    main()
