#!/usr/bin/env python3
"""
compare_frameworks.py – rovnaký test (FinQA alebo BookSQL) na viacerých frameworkoch.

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
    python3 skripty/compare_frameworks.py --n 10      # všetky zapnuté frameworky, 3 opakovania
    python3 skripty/compare_frameworks.py --n 10 --only ollama --reps 1
    python3 skripty/compare_frameworks.py --n 10 --power      # Mac: raz sa spýta heslo pre powermetrics

Každé opakovanie server znovu spustí (vlastný cold start). Čas do prvého tokenu
(TTFT) sa meria na strane klienta cez streaming – rovnako pre všetky frameworky.
Iba štandardná knižnica; voliteľne psutil (pamäť, CPU) a pynvml (NVIDIA).
"""

import argparse
import json
import math
import os
import subprocess
import sys
import threading
import time

from datasety import booksql
from datasety.finqa import (
    PROMPTS,
    SCORING_VERSION,
    build_prompt,
    evaluate,
    question_category,
)
from datasety.nacitanie import (
    dataset_info,
    load_dataset,
    prepare_booksql,
    select_booksql,
)
from meranie.klienti import CLIENTS
from meranie.konfiguracia import default_config_path
from meranie.metadata import (
    model_already_loaded,
    platform_info,
    platform_slug,
    script_version,
    server_details,
)
from meranie.monitor import Monitor, keep_sudo_alive
from meranie.pomocne import (
    ROOT,
    cached_sha256,
    chown_to_sudo_user,
    iso,
    rnd,
    sh,
    show_path,
    slug,
    write_json_atomic,
)
from meranie.servery import (
    CleanupError,
    prepare_frameworks,
    start_server,
    stop_server,
)

MAX_ERRORS_IN_ROW = 3  # po toľkých chybách za sebou beh ukončíme

# Výsledok požiadavky, ktorá skončila chybou.
EMPTY_RESULT = {
    "ttft": None,
    "total": None,
    "content": "",
    "reasoning": "",
    "out_tokens": None,
    "in_tokens": None,
    "reasoning_tokens": None,
    "finish_reason": None,
    "server_timings": None,
    "token_source": None,
}

# Údaje o pamäti, ktoré si zapíšeme hneď po načítaní modelu.
MEMORY_COLUMNS = (
    "proc_rss_mb",
    "sys_mem_mb",
    "gpu_mem_mb",
    "gpu_alloc_mb",
    "proc_footprint_mb",
    "proc_gpu_mem_mb",
)

# ======================================================================
# Jeden beh = jeden framework × jedno opakovanie -> vlastný priečinok
# ======================================================================


class Run:
    """Jeden beh merania: všetko, čo o ňom vieme, a jeho jednotlivé kroky."""

    def __init__(self, fw, rep, data, args, cfg, plat):
        self.fw = fw  # nastavenia frameworku z konfigurácie
        self.rep = rep  # cislo opakovania
        self.args = args
        self.plat = plat
        self.client = CLIENTS[fw["api"]]  # fuknkcia, ktora pošle otazku serveru
        self.context = cfg.get("context", 16384)
        self.task = getattr(args, "booksql_task", None)  # None = FinQA

        if self.task:
            self.variant = "sql"
            self.system = booksql.SYSTEM_PROMPT
        else:
            self.variant = args.prompt
            self.system = PROMPTS[args.prompt]

        self.max_tokens = args.max_tokens
        if not self.max_tokens:
            if args.prompt == "cot":
                self.max_tokens = 1024  # model pise aj postup
            else:
                self.max_tokens = 64

        self.idle_s = 0
        if not args.no_monitor:
            self.idle_s = getattr(args, "idle_baseline", 0)

        # Otázky pripravíme vopred, aby to nezaťažovalo počítač počas merania.
        self.questions = []
        for item in data:
            self.questions.append((item, self.messages(item), self.category(item)))

        self.proc = None  # proces servera, ak sme ho spustili my
        self.monitor = None
        self.requests_file = None
        self.state = "running"
        self.interrupted = False  # používatel stlačil Ctrl+C
        self.correct = []  # hodnotenie každej otázky bez chyby

        self.started = time.time()
        self.model_slug = fw.get("model_slug") or fw["model"].split("/")[-1]
        self.run_id = self.make_run_id()
        self.run_dir = os.path.join(args.outdir, self.run_id)
        os.makedirs(self.run_dir)  # nikdy neprepisuje existujuci beh

    # ---------- príprava ----------

    def messages(self, item):
        """Správy pre model: všeobecný pokyn a samotná otázka."""

        if self.task:
            text = self.task.prompt(item)
        else:
            text = build_prompt(item)

        return [
            {"role": "system", "content": self.system},
            {"role": "user", "content": text},
        ]

    def category(self, item):
        """Druh otázky, aby analýza vedela porovnať presnosť podľa kategórií."""

        if self.task:
            return {"category": "sql", "steps": None, "evidence": "database"}

        return question_category(item)

    def make_run_id(self):
        """Názov behu, napr. 2026-12-18_051935_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1."""

        parts = [
            time.strftime("%Y-%m-%d_%H%M%S", time.localtime(self.started)),
            self.plat["slug"],
            slug(self.fw["name"]),
            slug(self.model_slug),
            slug(self.fw.get("quant") or "na"),
            self.variant,
            f"r{self.rep}",
        ]

        return "_".join(parts)

    def create_meta(self, script_ver, ds_info):
        """Pripraví obsah run.json. Čo ešte nevieme, je None a doplní sa neskôr."""

        fw = self.fw
        args = self.args

        if self.task:
            scoring_version = booksql.SCORING_VERSION
            primary_scoring = "local_execution"
            cost_scope = "inference_requests_only"
        else:
            scoring_version = SCORING_VERSION
            primary_scoring = "strict"
            cost_scope = "requests_only"

        self.meta = {
            "schema_version": 2,
            "run_id": self.run_id,
            "started_at": iso(self.started),
            "finished_at": None,
            "script_version": script_ver,
            "note": args.note,
            "platform": self.plat,
            "framework": {
                "name": fw["name"],
                "version": None,
                "version_raw": sh(fw.get("version_cmd")),
                "backend": fw.get("backend"),
                "api": fw["api"],
                "base_url": fw["base_url"],
                "start_cmd": fw.get("start_cmd"),
                "stop_cmd": fw.get("stop_cmd"),
                "start_mode": fw.get("start_mode", "persistent"),
                "process_names": fw.get("process_names"),
                "extra_body": fw.get("extra_body") or {},
            },
            "model": {
                "id": fw["model"],
                "slug": self.model_slug,
                "quant": fw.get("quant"),
                "file": fw.get("model_file"),
                "size_on_disk_bytes": None,
                "sha256": None,
                "hf_revision": None,
                "details": None,
            },
            "settings": {
                "context": self.context,
                "temperature": 0,
                "max_tokens": self.max_tokens,
                "thinking": False,
                "prompt_variant": self.variant,
                "system_prompt": self.system,
                "concurrency": 1,
                "rep": self.rep,
                "reps": args.reps,
                "monitor_interval_s": args.interval,
                "power": None,
                "idle_baseline_s": self.idle_s,
                "monitor_enabled": not args.no_monitor,
                "sensor_interval_s": args.sensor_interval,
                "quiet": args.quiet,
                "framework_order": args.order,
                "scoring_version": scoring_version,
                "primary_scoring": primary_scoring,
                "cost_scope": cost_scope,
            },
            "phases": {},  # časy začiatku a konca jednotlivých krokov
            "dataset": ds_info,
            "cold_start": {
                "load_time_s": None,
                "mem_after_load": None,
                "warmup_requests": 0,
                "server_memory": None,
            },
            "status": {
                "state": "running",
                "requests_done": 0,
                "error_count": 0,
                "error": None,
            },
        }

        self.save_meta()

    def save_meta(self):
        """Uloží aktuálny stav do run.json."""

        write_json_atomic(os.path.join(self.run_dir, "run.json"), self.meta)

    def start_monitor(self):
        """Spustí meranie pamäte a energie ešte pred štartom servera."""

        self.monitor = Monitor(
            os.path.join(self.run_dir, "monitor.csv"),
            self.fw.get("process_names"),
            self.args.power,
            self.args.interval,
            self.args.sensor_interval,
            enabled=not self.args.no_monitor,
        )

        self.meta["settings"]["power"] = self.monitor.power_source
        self.monitor.start()
        self.requests_file = open(
            os.path.join(self.run_dir, "requests.jsonl"), "w", encoding="utf-8"
        )

    # ---------- kroky merania ----------

    def measure(self, warm_item):
        """Celé meranie v poradí: kľud, načítanie modelu, zahriatie, otázky."""

        # Ak mpdel je uz v pamati, server ho nemusi nacitat a teda neni to cold_start
        loaded = model_already_loaded(self.fw)
        self.meta["cold_start"]["model_already_loaded"] = loaded

        self.measure_idle()
        self.load_model()
        self.warm_up(warm_item)
        self.ask_all()

    def measure_idle(self):
        """Par sekund meria pocitac v stave pokoja, aby sme vedeli, kolko energie a pamate spotrebuje bez modelu"""

        if self.idle_s > 0:
            self.meta["phases"]["idle_start"] = time.time()
            time.sleep(self.idle_s)
            self.meta["phases"]["idle_end"] = time.time()

    def load_model(self):
        """Spusti server, nacita model a zmeria, ako dlho to trvalo"""

        cold_start = self.meta["cold_start"]
        self.meta["phases"]["load_start"] = time.time()

        clock = time.perf_counter()
        self.proc = start_server(self.fw, self.run_dir, self.args.startup_timeout)

        # Niektore frameworky (napr. Ollama) sa spustia okamzite, ale model sa nacita az pri prvej otazke, tak posleme kratku otazku, aby sa model nacital a zmerali sa casy
        first_message = [{"role": "user", "content": "Say OK."}]
        self.client(self.fw, first_message, 8, self.context)
        cold_start["load_time_s"] = round(time.perf_counter() - clock, 3)
        self.meta["phases"]["load_end"] = time.time()

        memory = {}
        for column in MEMORY_COLUMNS:
            memory[column] = self.monitor.latest.get(column)
        cold_start["mem_after_load"] = memory

        self.add_server_details()
        self.save_meta()
        print(
            f"  pripravené za {cold_start['load_time_s']} s (štart + načítanie modelu)"
        )

    def add_server_details(self):
        """Doplní do run.json, čo o sebe a o modeli prezradil bežiaci server."""

        server = server_details(self.fw)
        self.meta["cold_start"]["server_memory"] = server["memory"]

        framework = self.meta["framework"]
        framework["version"] = server["version"]
        if not framework["version"]:
            framework["version"] = None
            if framework["version_raw"]:
                # Server verziu neprezradil, pouzijeme prvy riadok z vystupu prikazu na zistenie verzie
                framework["version"] = framework["version_raw"].splitlines()[0]

        model = self.meta["model"]
        if not model["file"]:
            model["file"] = server["file"]

        model["sha256"] = server["sha256"]
        model["details"] = server["details"]
        model["hf_revision"] = server["revision"]

        if server["size"]:
            model["size_on_disk_bytes"] = server["size"]

    def warm_up(self, warm_item):
        """Zahrieva server pred hlavnym meranim."""

        # Otazka musi byt mimo meranej vzrky, inač by server otazku pamatal a ovplyvnilo by to meranie
        count = self.args.warmup
        if warm_item is None:
            if count:
                print("  ! dataset nemá položku mimo vzorky – zahrievanie preskočené")
            count = 0

        self.meta["phases"]["warmup_start"] = time.time()
        for _ in range(count):
            self.client(
                self.fw, self.messages(warm_item), self.max_tokens, self.context
            )
            self.meta["cold_start"]["warmup_requests"] += 1

        self.meta["phases"]["warmup_end"] = time.time()
        self.save_meta()

    def ask_all(self):
        """Program postupne polozi vsetky otazky a ulozi ich vysledky do requests.jsonl. Ak je chyba, ulozi sa aj do run.json."""

        status = self.meta["status"]
        errors_in_row = 0
        for i, (item, messages, category) in enumerate(self.questions, 1):
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(
                    f"server skončil počas behu (kód {self.proc.returncode}) – pozri server.log"
                )
            row = self.ask(i, item, messages, category)

            self.requests_file.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.requests_file.flush()  # odpoved je na disku skor, ako sa nacita dalsia otazka
            status["requests_done"] = i

            if row["error"]:
                status["error_count"] += 1
                errors_in_row += 1
            else:
                self.correct.append(row["correct"])
                errors_in_row = 0

            if not self.args.quiet:
                self.print_row(row)

            if errors_in_row >= MAX_ERRORS_IN_ROW:
                raise RuntimeError(
                    f"{MAX_ERRORS_IN_ROW} chyby po sebe – beh ukončený "
                    f"(posledná: {row['error']})"
                )

    def ask(self, i, item, messages, category):
        """Polozi jednu otazku, zmeria cas a vrati riadok pre requests.jsonl."""

        error = None
        t_start = time.time()
        clock = time.perf_counter()
        try:
            result = self.client(self.fw, messages, self.max_tokens, self.context)
        except Exception as problem:
            error = f"{type(problem).__name__}: {problem}"
            result = dict(EMPTY_RESULT)
            result["total"] = time.perf_counter() - clock
        t_end = time.time()

        if self.task:
            gold = item["query"]
            scoring = booksql.pending_score(result["content"])  # SQL sa spustí neskôr
        else:
            gold = item["qa"].get("exe_ans")
            scoring = evaluate(result["content"], gold, self.args.prompt)

        row = {"run_id": self.run_id, "idx": i, "question_id": item.get("id")}
        row.update(category)
        row.update(
            {
                "t_start": round(t_start, 3),
                "t_end": round(t_end, 3),
                "ttft_s": rnd(result["ttft"], 4),
                "total_s": rnd(result["total"], 4),
                "in_tokens": result["in_tokens"],
                "out_tokens": result["out_tokens"],
                "reasoning_tokens": result["reasoning_tokens"],
                "reasoning_chars": len(result["reasoning"]),
                "finish_reason": result["finish_reason"],
                "token_source": result["token_source"],
                "server_timings": result["server_timings"],
                "raw_response": result["content"],
                "reasoning": result["reasoning"] or None,
                "parsed_answer": scoring["parsed_answer"],
                "gold_answer": gold,
                "correct": scoring["correct_strict"],
            }
        )
        row.update(scoring)
        row["error"] = error
        if error:
            # Bez odpovede nie je co hodnotiť.
            row["correct"] = None
            row["format_ok"] = None
        return row

    def print_row(self, row):
        """Vypíše priebežný stav behu: číslo otázky, čas, počet tokenov, správnosť a prípadnú chybu."""

        if row["error"]:
            mark = "!"
        elif self.task:
            mark = "?"  # SQL sa vyhodnotí až po meraní
        elif row["correct"]:
            mark = "✓"
        else:
            mark = "✗"

        text = (
            f"  [{row['idx']}/{len(self.questions)}] {mark} "
            f"gold={row['gold_answer']} pred={row['parsed_answer']} | "
            f"TTFT {row['ttft_s']} s | {row['out_tokens']} tok | {row['total_s']} s"
        )

        if row["finish_reason"] == "length":
            text += " ✂ orezané (max_tokens)"
        if row["error"]:
            text += f" | CHYBA: {row['error']}"

        print(text)

    # ---------- ukončenie ----------

    def unload(self):
        """Vypne server a overi, ze model uz nie je v pamati. Pouziva sa aj po chybe alebo preruseni"""

        status = self.meta["status"]
        self.meta["phases"]["unload_start"] = time.time()

        try:
            stop_server(self.fw, self.proc)
            self.meta["cleanup"] = {"state": "verified", "error": None}
        except Exception as error:
            message = f"Uvoľnenie modelu zlyhalo: {type(error).__name__}: {error}"
            self.meta["cleanup"] = {"state": "failed", "error": message}
            self.state = "failed"

            if status["error"]:
                status["error"] += "; " + message
            else:
                status["error"] = message
        finally:
            self.meta["phases"]["unload_end"] = time.time()
            self.monitor.stop()
            self.requests_file.close()

    def add_model_hash(self):
        """Doplni velkost a sha256 modelu do run.json. Ak sa nepodarilo nacitat, nechame None."""

        # Spravime to az o vypnuti servera, aby to neovplyvnilo merania
        model = self.meta["model"]
        if not model["file"] or not os.path.isfile(model["file"]):
            return

        model["size_on_disk_bytes"] = os.path.getsize(model["file"])
        if not model["sha256"] and not self.interrupted:
            try:
                model["sha256"] = cached_sha256(model["file"])
            except (OSError, KeyboardInterrupt):
                pass

    def score_sql(self):
        """Pri BookSQL spusti vygenerovane dotazy, keď už model nie je v pamäti."""

        if not self.task or self.interrupted:
            return

        if self.meta["cleanup"]["state"] != "verified":
            return

        try:
            scores = booksql.score_run(self.task, self.run_dir)
        except Exception as error:
            self.state = "failed"
            self.meta["status"]["error"] = f"Vyhodnotenie SQL zlyhalo: {error}"
            self.meta["evaluation"] = {"state": "failed", "error": str(error)}
            return

        self.correct = []

        for score in scores:
            self.correct.append(score["correct_strict"])
        self.meta["evaluation"] = {"state": "completed", "file": "evaluation.json"}

    def finish(self):
        """Doplni posledne udaje do run.json a vypise vysledok behu. Vrati slovnik s vysledkom behu."""

        status = self.meta["status"]
        self.add_model_hash()
        self.score_sql()
        status["state"] = self.state
        self.meta["monitor_diagnostics"] = self.monitor.diagnostics()
        self.meta["finished_at"] = iso(time.time())
        self.save_meta()
        chown_to_sudo_user(self.run_dir)

        correct_count = 0
        for correct in self.correct:
            if correct:
                correct_count += 1

        label = "striktne"
        if self.task:
            label = "SQL execution"
        text = (
            f"  → {self.state}: {correct_count}/{status['requests_done']} "
            f"{label} správne, chýb {status['error_count']}"
        )
        if status["error"]:
            text += f" | {status['error']}"
        print(text)

        return {
            "framework": self.fw["name"],
            "rep": self.rep,
            "state": self.state,
            "correct": correct_count,
            "answered": len(self.correct),
            "attempted": status["requests_done"],
            "cleanup_failed": self.meta["cleanup"]["state"] != "verified",
            "errors": status["error_count"],
            "run_id": self.run_id,
        }


def run_one(fw, rep, data, warm_item, args, cfg, plat, script_ver, ds_info):
    """Zmeria jeden framework v jednom opakovaní a vráti stručný výsledok."""

    run = Run(fw, rep, data, args, cfg, plat)
    run.create_meta(script_ver, ds_info)
    print(
        f"\n=== {fw['name']} r{rep}/{args.reps} ({fw['base_url']}, model {fw['model']}) ==="
    )
    print(f"  priečinok: {show_path(run.run_dir)}")

    run.start_monitor()
    status = run.meta["status"]

    try:
        run.measure(warm_item)
        run.state = "completed"
    except KeyboardInterrupt:
        run.state = "aborted"
        run.interrupted = True
        status["error"] = "prerušené používateľom (Ctrl+C)"
    except Exception as error:
        run.state = "failed"
        status["error"] = f"{type(error).__name__}: {error}"
    finally:
        run.unload()

    result = run.finish()
    if run.interrupted:
        raise KeyboardInterrupt  # aby sa zastavili aj ďalšie behy
    return result


# ======================================================================
# Nastavenia z príkazového riadka
# ======================================================================


def stop_with_error(message):
    """Vypiše chybu v nastaveniach alebo datach a ukonči skript."""

    print(f"Chyba: {message}", file=sys.stderr)

    sys.exit(2)


def parse_arguments():
    """Prečíta a skontroluje nastavenia z príkazového riadka."""

    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--config",
        default=default_config_path(),
        help="predvolene config/frameworks_mac.json na Macu, inak frameworks_linux.json",
    )
    ap.add_argument("--dataset", choices=["finqa", "booksql"], default="finqa")
    ap.add_argument("--data", default=None)
    ap.add_argument(
        "--database",
        default=os.path.join(ROOT, "data/booksql/raw/BookSQL/accounting.sqlite"),
    )
    ap.add_argument("--sql-now", help="pevný referenčný dátum YYYY-MM-DD (BookSQL)")
    ap.add_argument("--sql-timeout", type=float, default=5.0)
    ap.add_argument("--sql-max-rows", type=int, default=10000)
    ap.add_argument(
        "--validate-only",
        action="store_true",
        help="overiť dáta/SQL bez spustenia modelov",
    )
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument(
        "--reps",
        type=int,
        default=3,
        help="opakovania; každé so samostatným štartom servera",
    )
    ap.add_argument(
        "--warmup", type=int, default=1, help="zahrievacie otázky (nezapočítavajú sa)"
    )
    ap.add_argument("--prompt", choices=["answer", "cot"], default="cot")
    ap.add_argument("--max_tokens", type=int, default=None)
    ap.add_argument("--only", default=None, help="napr. llama.cpp,ollama")
    ap.add_argument(
        "--power",
        action="store_true",
        help="merať energiu (Mac: powermetrics cez sudo)",
    )
    ap.add_argument(
        "--interval", type=float, default=0.2, help="perióda monitoringu v s"
    )
    ap.add_argument(
        "--sensor_interval",
        type=float,
        default=1.0,
        help="perióda drahšieho ioreg na Macu v s",
    )
    ap.add_argument(
        "--no-monitor",
        action="store_true",
        help="vypnúť senzory pre kontrolný beh réžie",
    )
    ap.add_argument(
        "--idle_baseline",
        type=float,
        default=5.0,
        help="s merania kľudového stavu pred štartom servera (baseline výkonu a pamäte)",
    )
    ap.add_argument(
        "--quiet",
        action="store_true",
        help="nevypisovať jednotlivé otázky; JSONL sa stále flushuje",
    )
    ap.add_argument(
        "--order",
        choices=["rotate", "fixed"],
        default="rotate",
        help="poradie frameworkov medzi opakovaniami",
    )
    ap.add_argument(
        "--sample", help="JSON zoznam pevných question_id; n sa potom nepoužije"
    )
    ap.add_argument(
        "--startup_timeout",
        type=int,
        default=600,
        help="s na štart servera (vrátane sťahovania)",
    )
    ap.add_argument(
        "--platform",
        default=None,
        help="názov platformy v názve behu (inak z configu / automaticky)",
    )
    ap.add_argument(
        "--note", default=None, help="poznámka k behu (uloží sa do run.json)"
    )
    ap.add_argument(
        "--outdir",
        default=os.path.join(ROOT, "vysledky"),
        help="kam ukladať priečinky behov",
    )
    args = ap.parse_args()

    if args.data is None:
        if args.dataset == "booksql":
            args.data = os.path.join(ROOT, "data/booksql/raw/BookSQL/val.json")
        else:
            args.data = os.path.join(ROOT, "data/finqa/test.json")
    if args.dataset == "booksql":
        args.prompt = "answer"
        if args.max_tokens is None:
            args.max_tokens = 2048

    if args.n < 1 or args.reps < 1 or args.warmup < 0:
        ap.error("n a reps musia byť kladné, warmup nezáporné")
    for interval in (args.interval, args.sensor_interval):
        if not math.isfinite(interval) or interval < 0.05:
            ap.error("intervaly musia byť aspoň 0.05 s")
    if args.max_tokens is not None and args.max_tokens < 1:
        ap.error("max_tokens musí byť kladné")
    if args.no_monitor and args.power:
        ap.error("--no-monitor a --power sa nedajú kombinovať")
    return args


def choose_frameworks(cfg, only):
    """Vyberie frameworky z --only; inak všetky, ktoré sú v konfigurácii zapnuté."""

    wanted = []
    if only:
        for name in only.split(","):
            wanted.append(name.strip())

    chosen = []
    for fw in cfg["frameworks"]:
        if only:
            use = fw["name"] in wanted
        else:
            use = fw.get("enabled", True)
        if use:
            chosen.append(fw)

    return chosen


# ======================================================================
# Výber otázok
# ======================================================================


def load_sample(path, dataset):
    """Vráti otázky, ktorých ID sú v súbore --sample, v rovnakom poradí."""

    with open(path) as file:
        ids = json.load(file)
    if not isinstance(ids, list) or not ids:
        raise ValueError("sample musí byť neprázdny JSON zoznam ID")

    questions = {}  # ID -> otázka
    for item in dataset:
        questions[item["id"]] = item

    data = []
    used = set()
    for question_id in ids:
        if not isinstance(question_id, str):
            raise ValueError("sample musí byť neprázdny JSON zoznam ID")
        if question_id in used or question_id not in questions:
            raise ValueError("sample obsahuje duplicitné alebo neznáme ID")
        used.add(question_id)
        data.append(questions[question_id])

    return data


def choose_questions(args, dataset):
    """Vyberie merane otazky. Vrati otazky a slovnik s informaciami o vybere (filter, order, skipped)"""

    if not dataset:
        raise ValueError("dataset je prázdny")
    if args.sample:
        return load_sample(args.sample, dataset), None
    if args.dataset != "booksql":
        return dataset[: args.n], None

    if args.n > len(dataset):
        raise ValueError(
            f"Dataset má iba {len(dataset)} otázok, požadovaných {args.n}."
        )

    data, skipped = select_booksql(args, dataset)

    selection = {
        "filter": booksql.SAMPLE_FILTER,
        "order": "file_order",
        "skipped": skipped,
    }

    return data, selection


def find_warm_item(dataset, data):
    """Najde prvu otazku, ktora nie je medzi meranymi a moze byt pouzita na zohrievanie modelu. Ak nie je, vrati None"""

    selected = set()

    for item in data:
        selected.add(item["id"])
    for item in dataset:
        if item["id"] not in selected:
            return item

    return None


def print_validation(args, ds_info, selection):
    """Vypis pre --validate-only: data sú v poriadku, modely sa nespušťaju."""

    print(
        f"Dataset {ds_info['name']}: overených {ds_info['n']} otázok, "
        f"SHA-256 {ds_info['sha256']}"
    )

    if not args.booksql_task:
        return

    print(f"Referenčný dátum: {args.sql_now}")

    if args.booksql_task.normalise:
        print("Normalizácia literálov: áno (všetky texty v DB sú malými písmenami)")
    else:
        print("Normalizácia literálov: nie (DB obsahuje veľké písmená)")

    if selection:
        skipped = selection["skipped"] or "žiadne"
        print(f"Vynechané neinformatívne referencie pred výberom: {skipped}")


# ======================================================================
# Celá séria: všetky frameworky × všetky opakovania
# ======================================================================


def start_sudo(args):
    """Na Macu spusti vlakno, ktore udrziava sudo aktivne pri behu skriptu, aby sa mohlo merat powermetrics"""
    stop = threading.Event()

    if args.power and sys.platform == "darwin" and os.geteuid() != 0:
        print("powermetrics potrebuje sudo – zadaj heslo (raz na celý beh):")
        if subprocess.run(["sudo", "-v"]).returncode != 0:
            sys.exit("sudo zlyhalo – spusti bez --power alebo zadaj správne heslo.")
        threading.Thread(target=keep_sudo_alive, args=(stop,), daemon=True).start()

    return stop


def rotate_frameworks(fws, rep, order):
    """Spravi poradie frameworkov pre dane opakovanie. Ak je order=rotate, aby nebol stale prvy ten isty framework (na studenom pocitaci)"""

    # Striedame ich, aby nebol stále ten istý prvý (na studenom počítači).
    if order == "fixed":
        return fws
    offset = (rep - 1) % len(fws)

    return fws[offset:] + fws[:offset]


def run_all(fws, data, warm_item, args, cfg, plat, script_ver, ds_info, results):
    """Spusti vsetky behy a postupne ich pridava do zoznamu results."""

    unavailable = []  # frameworky, ktoré nezodpovedali ani jednu otázku
    prepare_frameworks(fws)

    for rep in range(1, args.reps + 1):
        for fw in rotate_frameworks(fws, rep, args.order):
            if fw["name"] in unavailable:
                continue

            result = run_one(
                fw, rep, data, warm_item, args, cfg, plat, script_ver, ds_info
            )

            results.append(result)

            if result["cleanup_failed"]:
                raise CleanupError(
                    f"{fw['name']}: model sa nepodarilo preukázateľne uvoľniť; "
                    "ďalší framework sa nespustí"
                )

            if result["state"] == "failed" and result["answered"] == 0:
                print(f"  ✗ {fw['name']}: ďalšie opakovania preskakujem")
                unavailable.append(fw["name"])


def print_results(results, outdir):
    """Vypise vysledky."""
    if not results:
        return

    print("\nBehy (metriky počíta analyza.py):")

    for result in results:
        accuracy = "–"

        if result["attempted"]:
            accuracy = f"{result['correct']}/{result['attempted']}"

        print(
            f"  {result['framework']:<10} r{result['rep']}  {result['state']:<9}  "
            f"správne {accuracy:<6}  chýb {result['errors']}  {result['run_id']}"
        )

    print(f"\nVýsledky: {show_path(outdir)}/")


def main():
    """Vráti 0, ak všetko prebehlo bez chyby, 1 pri chybe a 130 po Ctrl+C."""
    args = parse_arguments()

    if not os.path.exists(args.config):
        stop_with_error(f"konfigurácia {args.config} neexistuje")
    with open(args.config) as file:
        cfg = json.load(file)
    fws = choose_frameworks(cfg, args.only)
    if not fws:
        sys.exit("Žiadny framework na test (skontroluj enabled / --only).")

    # Vsetky data si najprv nacitame a overime, aby sa behy frameworkov nespustali, ak je dataset zly
    try:
        dataset = load_dataset(args)
        data, selection = choose_questions(args, dataset)
        warm_item = find_warm_item(dataset, data)
        ds_info = dataset_info(args.data, data, warm_item)
        args.booksql_task = prepare_booksql(args, data)
    except (OSError, ValueError, booksql.sqlite3.Error) as error:
        stop_with_error(error)
    if args.booksql_task:
        ds_info["name"] = "booksql"
        ds_info["database"] = args.booksql_task.metadata
        if selection:
            ds_info["selection"] = selection
    if args.validate_only:
        print_validation(args, ds_info, selection)
        return 0

    os.makedirs(args.outdir, exist_ok=True)
    plat = platform_info()
    plat["slug"] = args.platform or cfg.get("platform") or platform_slug(plat)
    script_ver = script_version()
    sudo_stop = start_sudo(args)

    names = []
    for fw in fws:
        names.append(fw["name"])
    print(
        f"Platforma: {plat['slug']} ({plat.get('chip')}, {plat.get('ram_gb')} GB) | "
        f"frameworky: {', '.join(names)} | otázok: {len(data)} | "
        f"opakovaní: {args.reps} | prompt: {args.prompt}"
    )

    results = []
    exit_code = 0
    try:
        run_all(fws, data, warm_item, args, cfg, plat, script_ver, ds_info, results)
    except KeyboardInterrupt:
        exit_code = 130
        print("\nPrerušené – rozpracovaný beh je uložený so stavom 'aborted'.")
    except Exception as error:
        exit_code = 1
        print(f"\nMeranie zastavené: {error}")
    finally:
        sudo_stop.set()

    print_results(results, args.outdir)
    for result in results:
        if exit_code == 0 and (result["state"] != "completed" or result["errors"]):
            exit_code = 1

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
