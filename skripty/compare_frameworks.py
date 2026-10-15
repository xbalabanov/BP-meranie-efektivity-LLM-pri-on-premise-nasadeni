#!/usr/bin/env python3
"""
compare_frameworks.py – rovnaký FinQA test na viacerých frameworkoch, jeden po druhom.

Frameworky sa testujú POSTUPNE (nie súčasne): na 16 GB by sa viac modelov naraz
nezmestilo do pamäte a merania by sa navzájom ovplyvňovali. Skript každý server
(ak má zadaný start_cmd) sám spustí, počká, kým odpovedá, zmeria ho a vypne.

Použitie:
    python3 skripty/compare_frameworks.py --init      # vytvorí config/frameworks.json na úpravu
    python3 skripty/compare_frameworks.py --n 10      # otestuje všetky zapnuté frameworky
    python3 skripty/compare_frameworks.py --n 10 --only llama.cpp,ollama
    python3 skripty/compare_frameworks.py --n 10 --reps 3     # 3 opakovania kvôli časom
    sudo python3 skripty/compare_frameworks.py --n 10 --power # aj spotreba energie (Mac)

Čas do prvého tokenu (TTFT) sa meria na strane klienta cez streaming – rovnako
pre všetky frameworky. Iba štandardná knižnica; voliteľne psutil (pamäť),
pynvml (NVIDIA) a matplotlib (graf).
"""
import argparse, csv, json, os, re, shlex, signal, statistics, subprocess, sys, threading, time
import urllib.request, urllib.error

# Koreň repozitára – cesty fungujú bez ohľadu na to, odkiaľ sa skript spustí.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ======================================================================
# Predvolená konfigurácia (pomocou --init sa zapíše do frameworks.json)
# ======================================================================
GGUF = "unsloth/gemma-4-E4B-it-GGUF:Q4_K_M"   # OVERIŤ názov na huggingface.co
DEFAULT_CONFIG = {
    "_poznamka": "Pre férové porovnanie použi vo všetkých GGUF frameworkoch ten istý súbor. "
                 "enabled=false framework preskočí. Ak start_cmd chýba, skript počká, "
                 "kým server spustíš ručne. extra_body sa pridá do každej požiadavky.",
    "context": 16384,
    "frameworks": [
        {
            "name": "llama.cpp",
            "enabled": True,
            "api": "openai",
            "base_url": "http://localhost:8080/v1",
            "model": GGUF,
            "start_cmd": f"llama-server -hf {GGUF} -c 16384 --jinja --port 8080 -ngl 99",
            "stop_cmd": None,
            "process_names": ["llama-server"],
            "extra_body": {}
        },
        {
            "name": "ollama",
            "enabled": True,
            "api": "ollama",
            "base_url": "http://localhost:11434",
            "model": f"hf.co/{GGUF}",
            "start_cmd": None,
            "stop_cmd": f"ollama stop hf.co/{GGUF}",
            "process_names": ["ollama"],
            "extra_body": {}
        },
        {
            "name": "lmstudio",
            "enabled": True,
            "api": "openai",
            "base_url": "http://localhost:1234/v1",
            "model": "gemma-4-e4b-it",
            "start_cmd": "lms server start && lms load gemma-4-e4b-it --context-length 16384 -y",
            "stop_cmd": "lms unload --all; lms server stop",
            "process_names": ["LM Studio", "lms"],
            "extra_body": {}
        },
        {
            "name": "mlx-lm",
            "enabled": False,
            "api": "openai",
            "base_url": "http://localhost:8081/v1",
            "model": "mlx-community/gemma-4-E4B-it-4bit",
            "start_cmd": "mlx_lm.server --model mlx-community/gemma-4-E4B-it-4bit --port 8081",
            "stop_cmd": None,
            "process_names": ["mlx_lm.server", "python"],
            "extra_body": {}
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


# ======================================================================
# Klienti so streamingom (TTFT meraný na strane klienta)
# ======================================================================
def _post_stream(url, payload, timeout):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def run_openai(fw, messages, max_tokens, context, timeout=900):
    """OpenAI-kompatibilné /v1/chat/completions (llama.cpp, LM Studio, MLX-LM, vLLM...)."""
    payload = {"model": fw["model"], "messages": messages, "stream": True,
               "temperature": 0, "max_tokens": max_tokens,
               "stream_options": {"include_usage": True}}
    payload.update(fw.get("extra_body") or {})
    t0 = time.perf_counter()
    ttft, content, reasoning, chunks = None, [], [], 0
    usage, timings = None, None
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
    return {"ttft": ttft, "total": total, "content": "".join(content),
            "reasoning": "".join(reasoning), "out_tokens": out_tok, "in_tokens": in_tok,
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
            "in_tokens": final.get("prompt_eval_count"), "token_source": "ollama"}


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


def wait_until_up(fw, timeout_s):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if is_up(fw):
            return True
        time.sleep(1)
    return False


def start_server(fw, logdir, timeout_s):
    proc = None
    if fw.get("start_cmd"):
        if is_up(fw):
            print(f"  ⚠ na {fw['base_url']} už niečo beží – použijem to (skontroluj, či je to správny server)")
        else:
            log = open(os.path.join(logdir, f"server_{fw['name']}.log"), "w")
            print(f"  spúšťam: {fw['start_cmd']}")
            proc = subprocess.Popen(fw["start_cmd"], shell=True, stdout=log,
                                    stderr=subprocess.STDOUT, start_new_session=True)
    elif not is_up(fw):
        input(f"  Spusti server pre {fw['name']} ({fw['base_url']}) a stlač Enter...")
    if not wait_until_up(fw, timeout_s):
        raise RuntimeError(f"server {fw['name']} neodpovedá na {health_url(fw)} "
                           f"(pozri server_{fw['name']}.log)")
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
        subprocess.run(fw["stop_cmd"], shell=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    time.sleep(3)   # nechať systém uvoľniť pamäť


# ======================================================================
# Monitorovanie pamäte a energie (voliteľné)
# ======================================================================
class Monitor:
    def __init__(self, process_names, power, interval=0.5):
        self.names = [n.lower() for n in process_names or []]
        self.interval = interval
        self.samples_mem, self.samples_sys, self.samples_pow = [], [], []
        self._stop = threading.Event()
        self._thread = None
        self._pm = None
        self._nvml = None
        try:
            import psutil
            self.psutil = psutil
        except ImportError:
            self.psutil = None
        if power:
            self._init_power()

    def _init_power(self):
        try:
            import pynvml
            pynvml.nvmlInit()
            self._nvml = (pynvml, pynvml.nvmlDeviceGetHandleByIndex(0))
            return
        except Exception:
            pass
        if sys.platform == "darwin":
            if os.geteuid() != 0:
                print("  ⚠ meranie energie na Macu vyžaduje spustenie cez sudo – preskakujem")
                return
            self._pm = subprocess.Popen(
                ["powermetrics", "--samplers", "cpu_power,gpu_power", "-i", "500"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            threading.Thread(target=self._read_powermetrics, daemon=True).start()

    def _read_powermetrics(self):
        for line in self._pm.stdout:
            m = re.search(r"Combined Power.*?:\s*([\d.]+)\s*mW", line)
            if m and not self._stop.is_set():
                self.samples_pow.append(float(m.group(1)) / 1000.0)   # W

    def _proc_rss(self):
        total = 0
        for p in self.psutil.process_iter(["name", "cmdline", "memory_info"]):
            try:
                name = (p.info["name"] or "").lower()
                cmd = " ".join(p.info["cmdline"] or []).lower()
                if any(n in name or n in cmd for n in self.names):
                    total += p.info["memory_info"].rss
            except Exception:
                continue
        return total / 1e9

    def _loop(self):
        while not self._stop.is_set():
            if self.psutil:
                self.samples_mem.append(self._proc_rss())
                self.samples_sys.append(self.psutil.virtual_memory().used / 1e9)
            if self._nvml:
                pynvml, h = self._nvml
                try:
                    self.samples_pow.append(pynvml.nvmlDeviceGetPowerUsage(h) / 1000.0)
                    self.samples_mem.append(pynvml.nvmlDeviceGetMemoryInfo(h).used / 1e9)
                except Exception:
                    pass
            time.sleep(self.interval)

    def start(self):
        self._t0 = time.perf_counter()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self.duration = time.perf_counter() - self._t0
        if self._thread:
            self._thread.join(timeout=2)
        if self._pm:
            self._pm.terminate()
        avg_w = statistics.mean(self.samples_pow) if self.samples_pow else None
        return {
            "peak_mem_gb": round(max(self.samples_mem), 2) if self.samples_mem else None,
            "peak_sys_mem_gb": round(max(self.samples_sys), 2) if self.samples_sys else None,
            "avg_power_w": round(avg_w, 1) if avg_w else None,
            "energy_j": round(avg_w * self.duration, 1) if avg_w else None,
        }


# ======================================================================
# Beh jedného frameworku
# ======================================================================
def bench_framework(fw, data, warm_item, args, cfg, outdir):
    print(f"\n=== {fw['name']} ({fw['base_url']}, model {fw['model']}) ===")
    client = CLIENTS[fw["api"]]
    system = PROMPTS[args.prompt]
    max_tokens = args.max_tokens or (1024 if args.prompt == "cot" else 64)
    context = cfg.get("context", 16384)

    t_start = time.perf_counter()
    proc = start_server(fw, outdir, args.startup_timeout)
    rows, summary = [], {"framework": fw["name"], "model": fw["model"]}
    try:
        # zahrievací beh = zároveň načítanie modelu
        client(fw, [{"role": "user", "content": "Say OK."}], 8, context)
        summary["startup_and_load_s"] = round(time.perf_counter() - t_start, 1)
        print(f"  pripravené za {summary['startup_and_load_s']} s (štart + načítanie modelu)")
        # Zahrievame na otázke MIMO meranej vzorky. Keby to bola data[0], otázka 1
        # by ťažila z prefix cache (KV) a mala nereálne nízky TTFT – a každý
        # framework cachuje inak, takže by to skreslilo aj porovnanie medzi nimi.
        if args.warmup and warm_item is None:
            print("  ! dataset nemá položku mimo vzorky – zahrievanie preskočené")
        for _ in range(args.warmup if warm_item is not None else 0):
            client(fw, [{"role": "system", "content": system},
                        {"role": "user", "content": build_prompt(warm_item)}], max_tokens, context)

        mon = Monitor(fw.get("process_names"), args.power)
        mon.start()
        for rep in range(1, args.reps + 1):
            for i, item in enumerate(data, 1):
                msgs = [{"role": "system", "content": system},
                        {"role": "user", "content": build_prompt(item)}]
                try:
                    r = client(fw, msgs, max_tokens, context)
                    err = ""
                except Exception as e:
                    r = {"ttft": None, "total": None, "content": "", "reasoning": "",
                         "out_tokens": None, "in_tokens": None, "token_source": ""}
                    err = str(e)[:200]
                gold = item["qa"].get("exe_ans")
                pred = parse_number(r["content"])
                ok = is_correct(pred, gold)
                gen_s = (r["total"] - r["ttft"]) if (r["total"] and r["ttft"]) else None
                gen_tps = ((r["out_tokens"] - 1) / gen_s) if (gen_s and r["out_tokens"] and r["out_tokens"] > 1) else None
                row = {"framework": fw["name"], "rep": rep, "id": item.get("id"),
                       "gold": gold, "pred": pred, "correct": ok,
                       "ttft_s": round(r["ttft"], 3) if r["ttft"] else None,
                       "total_s": round(r["total"], 3) if r["total"] else None,
                       "in_tokens": r["in_tokens"], "out_tokens": r["out_tokens"],
                       "gen_tok_per_s": round(gen_tps, 1) if gen_tps else None,
                       "reasoning_chars": len(r["reasoning"]),
                       "token_source": r["token_source"],
                       "answer": r["content"].strip()[-300:], "error": err}
                rows.append(row)
                mark = "!" if err else ("✓" if ok else "✗")
                print(f"  [r{rep} {i}/{len(data)}] {mark} gold={gold} pred={pred} | "
                      f"TTFT {row['ttft_s']} s | {row['out_tokens']} tok | {row['total_s']} s"
                      + (f" | CHYBA: {err}" if err else ""))
        res = mon.stop()
        summary.update(res)
    finally:
        stop_server(fw, proc)

    # súhrn
    ok_rows = [r for r in rows if not r["error"]]
    first = [r for r in ok_rows if r["rep"] == 1]
    n_correct = sum(r["correct"] for r in first)
    tot_time = sum(r["total_s"] for r in ok_rows)
    gen_time = sum(r["total_s"] - r["ttft_s"] for r in ok_rows if r["ttft_s"])
    out_tok = sum((r["out_tokens"] or 0) - 1 for r in ok_rows if r["ttft_s"] and r["out_tokens"])
    ttfts = [r["ttft_s"] for r in ok_rows if r["ttft_s"]]
    totals = [r["total_s"] for r in ok_rows]
    in_tok = [r["in_tokens"] for r in ok_rows if r["in_tokens"]]
    summary.update({
        "questions": len(data), "reps": args.reps, "errors": len(rows) - len(ok_rows),
        "accuracy": round(n_correct / len(first), 3) if first else None,
        "correct": n_correct,
        "ttft_mean_s": round(statistics.mean(ttfts), 3) if ttfts else None,
        "ttft_sd_s": round(statistics.stdev(ttfts), 3) if len(ttfts) > 1 else None,
        "prompt_tok_per_s": round(sum(in_tok) / sum(ttfts), 1) if (in_tok and len(in_tok) == len(ttfts)) else None,
        "gen_tok_per_s": round(out_tok / gen_time, 1) if gen_time else None,
        "time_per_q_s": round(statistics.mean(totals), 2) if totals else None,
        "time_per_q_sd_s": round(statistics.stdev(totals), 2) if len(totals) > 1 else None,
        "time_per_correct_s": round(tot_time / args.reps / n_correct, 1) if n_correct else None,
    })
    if summary.get("energy_j") and n_correct:
        summary["energy_per_correct_j"] = round(summary["energy_j"] / args.reps / n_correct, 1)
    return rows, summary


# ======================================================================
# Výstupy
# ======================================================================
SUMMARY_COLS = [
    ("framework", "Framework"), ("accuracy", "Presnosť"), ("ttft_mean_s", "TTFT [s]"),
    ("prompt_tok_per_s", "Prompt [tok/s]"), ("gen_tok_per_s", "Gener. [tok/s]"),
    ("time_per_q_s", "Čas/otázku [s]"), ("time_per_correct_s", "Čas/správnu [s]"),
    ("peak_mem_gb", "Max. pamäť [GB]"), ("avg_power_w", "Príkon [W]"),
    ("energy_per_correct_j", "Energia/správnu [J]"), ("startup_and_load_s", "Štart [s]"),
]


def print_table(summaries):
    cols = [(k, h) for k, h in SUMMARY_COLS if any(s.get(k) is not None for s in summaries)]

    def cell(s, k):
        v = s.get(k)
        if v is None:
            return "–"
        if k == "accuracy":
            return f"{v:.0%}"
        return str(v)
    widths = [max(len(h), *(len(cell(s, k)) for s in summaries)) for k, h in cols]
    line = " | ".join(h.ljust(w) for (k, h), w in zip(cols, widths))
    print("\n" + line + "\n" + "-" * len(line))
    for s in summaries:
        print(" | ".join(cell(s, k).ljust(w) for (k, _), w in zip(cols, widths)))


def write_markdown(summaries, path, args):
    cols = [(k, h) for k, h in SUMMARY_COLS if any(s.get(k) is not None for s in summaries)]
    with open(path, "w") as f:
        f.write(f"# Porovnanie frameworkov – FinQA\n\n{time.strftime('%Y-%m-%d %H:%M')} | "
                f"otázok: {args.n} | opakovaní: {args.reps} | prompt: {args.prompt}\n\n")
        f.write("| " + " | ".join(h for _, h in cols) + " |\n")
        f.write("|" + "---|" * len(cols) + "\n")
        for s in summaries:
            vals = []
            for k, _ in cols:
                v = s.get(k)
                vals.append("–" if v is None else (f"{v:.0%}" if k == "accuracy" else str(v)))
            f.write("| " + " | ".join(vals) + " |\n")


def plot(summaries, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("(matplotlib nie je nainštalovaný – graf preskočený: pip3 install matplotlib)")
        return
    names = [s["framework"] for s in summaries]
    metrics = [("ttft_mean_s", "TTFT [s]"), ("gen_tok_per_s", "Generovanie [tok/s]"),
               ("time_per_q_s", "Čas na otázku [s]"), ("accuracy", "Presnosť")]
    fig, axes = plt.subplots(1, 4, figsize=(15, 3.8))
    for ax, (k, title) in zip(axes, metrics):
        vals = [s.get(k) or 0 for s in summaries]
        ax.bar(names, vals, color="#4C72B0")
        ax.set_title(title)
        ax.tick_params(axis="x", rotation=30)
        for i, v in enumerate(vals):
            ax.text(i, v, f"{v:.0%}" if k == "accuracy" else f"{v:g}", ha="center", va="bottom", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    print(f"Graf: {path}")


# ======================================================================
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--init", action="store_true", help="vytvoriť frameworks.json a skončiť")
    ap.add_argument("--config", default=os.path.join(ROOT, "config", "frameworks.json"))
    ap.add_argument("--data", default=os.path.join(ROOT, "data", "finqa", "test.json"))
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--reps", type=int, default=1, help="opakovania celej sady (kvôli časom)")
    ap.add_argument("--warmup", type=int, default=1, help="zahrievacie otázky (nezapočítavajú sa)")
    ap.add_argument("--prompt", choices=["answer", "cot"], default="cot")
    ap.add_argument("--max_tokens", type=int, default=None)
    ap.add_argument("--only", default=None, help="napr. llama.cpp,ollama")
    ap.add_argument("--power", action="store_true", help="merať energiu (Mac: spustiť cez sudo)")
    ap.add_argument("--startup_timeout", type=int, default=600, help="s na štart servera (vrátane sťahovania)")
    ap.add_argument("--outdir", default=None)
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
    outdir = args.outdir or os.path.join(ROOT, "stare_vysledky", time.strftime("porovnanie_%Y%m%d_%H%M"))
    os.makedirs(outdir, exist_ok=True)
    print(f"Frameworky: {', '.join(f['name'] for f in fws)} | otázok: {len(data)} | "
          f"opakovaní: {args.reps} | prompt: {args.prompt} | výstup: {outdir}/")

    all_rows, summaries = [], []
    for fw in fws:
        try:
            rows, summ = bench_framework(fw, data, warm_item, args, cfg, outdir)
            all_rows += rows
            summaries.append(summ)
        except KeyboardInterrupt:
            print("\nPrerušené.")
            break
        except Exception as e:
            print(f"  ✗ {fw['name']} preskočený: {e}")

    if not summaries:
        sys.exit("Žiadne výsledky.")
    with open(os.path.join(outdir, "detail.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    keys = sorted({k for s in summaries for k in s})
    with open(os.path.join(outdir, "suhrn.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(summaries)
    write_markdown(summaries, os.path.join(outdir, "suhrn.md"), args)
    print_table(summaries)
    plot(summaries, os.path.join(outdir, "porovnanie.png"))
    print(f"\nVýsledky: {outdir}/detail.csv, suhrn.csv, suhrn.md")


if __name__ == "__main__":
    main()
