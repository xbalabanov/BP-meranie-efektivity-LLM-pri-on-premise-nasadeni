#!/usr/bin/env python3
"""Celá séria meraní jedným príkazom: kontrola prostredia → frameworky → analýza.

--mode quick:     2 otázky na framework, rýchla kontrola, či všetko funguje.
--mode benchmark: 100 otázok, 3 opakovania (predvolené).
Modelové behy sa neprekrývajú; uvoľnenie modelu sa overuje pred ďalším behom.
"""

import argparse
import copy
import datetime
import importlib.util
import json
import os
import random
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import time
import urllib.parse
import uuid

import compare_frameworks as runner
from meranie import pomocne, servery

ROOT = Path(runner.ROOT)

INTERRUPTED = 130  # návratový kód programu po Ctrl+C


def arguments(argv=None):
    """Načíta nastavenia z príkazového riadka a doplní predvolené hodnoty."""

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--mode",
        choices=["quick", "benchmark"],
        default="benchmark",
        help="quick: 2 otázky na kontrolu; benchmark: 100 otázok",
    )
    ap.add_argument("--config", type=Path, default=Path(runner.default_config_path()))
    ap.add_argument(
        "--n", type=int, help="otázok v každom behu (quick=2, benchmark=100)"
    )
    ap.add_argument("--reps", type=int, help="opakovania frameworkov (quick=1, inak 3)")
    ap.add_argument(
        "--max_tokens",
        type=int,
        default=2048,
        help="limit odpovede (predvolene 2048 tokenov)",
    )
    ap.add_argument(
        "--seed", type=int, default=42, help="seed náhodnej vzorky pre benchmark"
    )
    ap.add_argument(
        "--verbose",
        action="store_true",
        help="vypísať výsledok každej otázky (quick automaticky)",
    )
    ap.add_argument(
        "--sample", type=Path, help="pevný JSON zoznam ID namiesto prvých n otázok"
    )
    ap.add_argument("--dataset", choices=["finqa", "booksql"], default="finqa")
    ap.add_argument("--data", type=Path)
    ap.add_argument(
        "--database",
        type=Path,
        default=ROOT / "data/booksql/raw/BookSQL/accounting.sqlite",
    )
    ap.add_argument("--sql-now", help="pevný referenčný dátum YYYY-MM-DD pre BookSQL")
    ap.add_argument("--sql-timeout", type=float, default=5.0)
    ap.add_argument("--sql-max-rows", type=int, default=10000)
    ap.add_argument(
        "--frameworks",
        default=(
            "llama.cpp,ollama,lmstudio,mlx-lm"
            if sys.platform == "darwin"
            else "llama.cpp,ollama"
        ),
        help="frameworky merania; na Macu predvolene všetky štyri",
    )
    ap.add_argument(
        "--bez-energie", action="store_true", help="na Macu vynechať powermetrics"
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="len vypísať plán, bez služieb, sudo a zápisu súborov",
    )
    ap.add_argument(
        "--outdir",
        type=Path,
        default=ROOT / "vysledky",
        help="koreň pre samostatný priečinok série",
    )
    ap.add_argument(
        "--resume",
        type=Path,
        help="pokračovať od začiatku nedokončeného bloku uloženej série",
    )

    args = ap.parse_args(argv)

    # Predvolené hodnoty závisia od datasetu a režimu
    if args.data is None:
        if args.dataset == "booksql":
            args.data = ROOT / "data/booksql/raw/BookSQL/val.json"
        else:
            args.data = ROOT / "data/finqa/test.json"
    if args.n is None:
        args.n = 2 if args.mode == "quick" else 100
    if args.reps is None:
        args.reps = 1 if args.mode == "quick" else 3

    if args.n < 1 or args.reps < 1:
        ap.error("n a reps musia byť kladné")
    if args.max_tokens < 1:
        ap.error("max_tokens musí byť kladné")
    if args.resume:
        check_resume_options(ap, sys.argv[1:] if argv is None else argv)

    # Cesty prevedieme na úplné, lebo merací skript sa spúšťa z koreňa projektu
    for name in ("config", "data", "outdir", "sample", "resume", "database"):
        path = getattr(args, name)
        if path is not None:
            setattr(args, name, path.expanduser().resolve())

    frameworks = []
    for name in args.frameworks.split(","):
        name = name.strip()

        if name and name not in frameworks:
            frameworks.append(name)

    if len(frameworks) == 0:
        ap.error("zoznam frameworkov je prázdny")
    args.frameworks = frameworks

    return args


def check_resume_options(ap, argv):
    """Pri --resume sa nastavenia nesmú meniť, séria by potom nebola jednotná."""

    for option in argv:
        name = option.split("=")[0]

        if name.startswith("--") and name not in ("--resume", "--dry-run"):
            ap.error("--resume preberá pôvodné nastavenia; možno pridať iba --dry-run")


def build_plan(args, run_dir, config_path, mac=None):
    """Zostaví príkaz pre compare_frameworks.py. Séria má jeden krok, frameworky a opakovania v ňom strieda compare_frameworks.py."""

    if mac is None:
        mac = sys.platform == "darwin"

    command = [sys.executable, str(ROOT / "skripty/compare_frameworks.py")]
    command += ["--config", str(config_path)]
    command += ["--data", str(args.data)]
    command += ["--n", str(args.n)]
    command += ["--outdir", str(run_dir)]
    if args.dataset == "booksql":
        command += ["--dataset", "booksql"]
        command += ["--database", str(args.database)]
        command += ["--sql-now", str(args.sql_now)]
        command += ["--sql-timeout", str(args.sql_timeout)]
        command += ["--sql-max-rows", str(args.sql_max_rows)]
    if args.mode != "quick" and not args.verbose:
        command += ["--quiet"]
    command += ["--max_tokens", str(args.max_tokens)]
    if args.sample:
        command += ["--sample", str(args.sample)]
    command += ["--only", ",".join(args.frameworks)]
    command += ["--reps", str(args.reps)]
    if args.mode == "quick":
        command += ["--note", "rychla kontrola"]
    else:
        command += ["--note", "standardny benchmark"]
    # Na Macu sa energia meria cez powermetrics, NVIDIA ju meria aj bez prepínača
    if mac and not args.bez_energie:
        command += ["--power"]

    step = {
        "name": args.mode,
        "block": "pilot",
        "command": command,
        "expected_runs": len(args.frameworks) * args.reps,
        "status": "pending",
        "runs": [],
    }

    return [step]


def command_value(command, flag, default=None):
    """Vráti hodnotu, ktorá v príkaze nasleduje za daným prepínačom."""

    if flag not in command:
        return default

    return command[command.index(flag) + 1]


def count_expected_runs(steps):
    """Počet behov vo všetkých krokoch, ktoré ešte nie sú hotové."""

    count = 0
    for step in steps:
        if step["status"] != "completed":
            count += step["expected_runs"]

    return count


def check_sample(path, data):
    """Načíta pevnú vzorku a overí, že jej ID sú v datasete a neopakujú sa."""

    ids = json.loads(path.read_text())
    if not isinstance(ids, list) or len(ids) == 0:
        raise RuntimeError("Vzorka musí byť neprázdny JSON zoznam ID.")

    for question_id in ids:
        if not isinstance(question_id, str):
            raise RuntimeError("Vzorka musí byť neprázdny JSON zoznam ID.")

    available = set()
    for item in data:
        available.add(item["id"])

    if len(set(ids)) != len(ids) or not set(ids).issubset(available):
        raise RuntimeError("Vzorka obsahuje duplicitné alebo neznáme ID.")

    return ids


def check_config(args):
    """Overí konfiguráciu, dataset a vzorku ešte pred spustením modelov. Vráti (konfigurácia, zapnuté frameworky podľa názvu, množina meraných frameworkov)."""

    config = json.loads(args.config.read_text())

    frameworks = {}
    for fw in config["frameworks"]:
        if fw.get("enabled", True):
            frameworks[fw["name"]] = fw

    required = set(args.frameworks)
    missing = []
    for name in sorted(required):
        if name not in frameworks:
            missing.append(name)

    if len(missing) > 0:
        raise RuntimeError(
            "V konfigurácii chýbajú zapnuté frameworky: " + ", ".join(missing)
        )

    if "ollama" in required and frameworks["ollama"].get("api") != "ollama":
        raise RuntimeError("Ollama musí používať natívny klient (api=ollama)")

    data = runner.load_dataset(args)
    if not data:
        raise RuntimeError("Dataset je prázdny.")

    ids = None
    if args.sample:
        ids = check_sample(args.sample, data)

    if args.dataset == "booksql":
        if ids is None:
            ids = booksql_selection(args, data)["ids"]
        check_booksql(args, data, ids)

    return config, frameworks, required


def check_booksql(args, data, ids):
    """Vykoná správne SQL vybraných otázok, aby sa chyba ukázala ešte pred meraním."""

    by_id = {}
    for item in data:
        by_id[item["id"]] = item

    selected = []
    for question_id in ids:
        selected.append(by_id[question_id])

    task = runner.prepare_booksql(args, selected)
    args.dataset_metadata = {
        "name": "booksql",
        "sha256": pomocne.file_sha256(str(args.data)),
        "database": task.metadata,
    }


def check_dataset_size(args, data):
    """Overí, že dataset má dosť otázok."""

    if args.n > len(data):
        raise RuntimeError(f"Dataset má iba {len(data)} otázok, požadovaných {args.n}.")


def booksql_selection(args, data=None):
    """Vyberie otázky BookSQL, ktorých správny výsledok nie je prázdny. Benchmark otázky najprv zamieša podľa seedu, quick ide v poradí súboru. Výber trvá dlhšie, preto sa uloží do args a druhýkrát sa už nepočíta."""

    if getattr(args, "booksql_selected", None) is not None:
        return args.booksql_selected

    if data is None:
        data = runner.load_dataset(args)
    check_dataset_size(args, data)

    seed = None
    order = "file_order"
    if args.mode == "benchmark":
        seed = args.seed
        order = "seeded_shuffle"
    items, skipped = runner.select_booksql(args, data, seed)

    ids = []
    for item in items:
        ids.append(item["id"])
    args.booksql_selected = {
        "filter": runner.booksql.SAMPLE_FILTER,
        "order": order,
        "seed": seed,
        "skipped": skipped,
        "ids": ids,
    }

    return args.booksql_selected


def benchmark_sample(args):
    """Náhodne vyberie otázky pre benchmark. Rovnaký seed dá vždy rovnaké otázky. Vráti None, ak sa vzorka nevyberá (quick alebo pevná vzorka cez --sample)."""

    if args.mode != "benchmark" or args.sample:
        return None
    if args.dataset == "booksql":
        return booksql_selection(args)["ids"]

    data = runner.load_dataset(args)
    check_dataset_size(args, data)

    ids = []
    for item in data:
        ids.append(item["id"])
    generator = random.Random(args.seed)

    return generator.sample(ids, args.n)


# ---------- Kontrola počítača ----------


def check_dependencies(frameworks, required, power):
    """Overí, že sú nainštalované potrebné programy a stiahnuté súbory modelov."""
    if not importlib.util.find_spec("psutil"):
        command = shlex.join([sys.executable, "-m", "pip", "install", "psutil"])
        raise RuntimeError(f"Chýba psutil pre meranie pamäte. Nainštaluj: {command}")

    for name in sorted(required):
        fw = frameworks[name]
        model_file = fw.get("model_file")
        if model_file and not Path(model_file).expanduser().is_file():
            raise RuntimeError(f"Chýba lokálny model pre {name}: {model_file}")
        if fw.get("start_cmd"):
            # Prvé slovo príkazu je program, ktorý sa má spustiť
            program = shlex.split(fw["start_cmd"])[0]
            if not shutil.which(program) and not (ROOT / program).is_file():
                raise RuntimeError(
                    f"Chýba príkaz {program} pre {name}. Nainštaluj ho alebo ho vynechaj cez --frameworks"
                )

    if power and not shutil.which("powermetrics"):
        raise RuntimeError(
            "Chýba powermetrics. Použi --bez-energie alebo oprav inštaláciu systému."
        )


def check_ac_power():
    """Na batérii môže Mac znížiť výkon, preto musí byť pripojený k napájaniu."""

    if sys.platform != "darwin":
        return

    result = subprocess.run(
        ["pmset", "-g", "batt"], capture_output=True, text=True, check=True
    )

    if "AC Power" not in result.stdout:
        raise RuntimeError("Pripoj Mac k napájaniu pred spustením merania.")


def keep_awake():
    """Na Macu spustí caffeinate, aby sa počítač počas merania neuspal."""

    if sys.platform != "darwin":
        return None

    program = shutil.which("caffeinate")
    if not program:
        raise RuntimeError("Chýba caffeinate pre zabránenie uspatiu počas merania.")

    # Prepínač -w zaručí, že caffeinate skončí spolu s týmto programom
    return subprocess.Popen(
        [program, "-i", "-s", "-w", str(os.getpid())],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


# ---------- Spustené procesy ----------


def stop_owned_process(proc, group=True):
    """Zastaví proces, ktorý spustil tento skript. Pri group=True zastaví aj procesy, ktoré tento proces sám spustil."""

    if proc is None or proc.poll() is not None:
        return

    if group:
        os.killpg(proc.pid, signal.SIGTERM)
    else:
        proc.terminate()

    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        # Proces na slušné ukončenie nereagoval, preto ho ukončíme nasilu
        if group:
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
        proc.wait()


def ensure_ollama(fw, series):
    """Ak Ollama nebeží, spustí ju. Už bežiacu službu používateľa nechá tak. Vráti spustený proces, alebo None, ak Ollama už bežala."""

    if servery.is_up(fw):
        return None

    host = urllib.parse.urlparse(fw["base_url"]).hostname
    if host not in ("localhost", "127.0.0.1", "::1"):
        raise RuntimeError(
            "Vzdialená Ollama neodpovedá; spusti ju na príslušnom stroji."
        )

    program = shutil.which("ollama")
    if not program:
        raise RuntimeError("Ollama nie je spustená a príkaz ollama sa nenašiel.")

    env = dict(os.environ)
    env["OLLAMA_HOST"] = fw["base_url"].rstrip("/")
    with (series / "ollama_service.log").open("w") as log:
        proc = subprocess.Popen(
            [program, "serve"],
            env=env,
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # vlastná skupina, aby sa dala celá zastaviť
        )

    started = False
    try:
        started = servery.wait_until_up(fw, 30, proc)
    finally:
        # Pri chybe alebo Ctrl+C nesmie Ollama ostať bežať
        if not started:
            stop_owned_process(proc)
    if not started:
        raise RuntimeError("Ollama sa nespustila; pozri ollama_service.log.")

    return proc


def validate_model(fw):
    """Overí, že model je v Ollame stiahnutý. Model sa pri tom nenačíta."""

    url = fw["base_url"].rstrip("/") + "/api/show"
    response = pomocne.http_json(url, {"model": fw["model"]}, timeout=15)

    if not response or response.get("error"):
        command = shlex.join(["ollama", "pull", fw["model"]])

        raise RuntimeError(
            f"Model Ollama nie je dostupný. Pred meraním spusti: {command}"
        )


def authorize_sudo():
    """Vypýta heslo na powermetrics ešte pred meraním."""

    print(
        "Na meranie energie autorizuj sudo. Celý skript spúšťaj ako bežný používateľ.",
        flush=True,
    )

    if subprocess.call(["sudo", "-v"]) != 0:
        raise RuntimeError("Sudo nebolo autorizované. Môžeš použiť --bez-energie.")


def run_child(command):
    """Spustí iný skript, počká na jeho koniec a vráti návratový kód. Skript ostáva v tom istom termináli, aby si sudo mohlo vypýtať heslo."""

    proc = subprocess.Popen(command, cwd=ROOT)
    try:
        return proc.wait()
    except KeyboardInterrupt:
        print("\nPrerušujem meranie; čakám na uloženie výsledkov...", flush=True)
        # Ctrl+C dostal od terminálu aj spustený skript, druhýkrát ho neposielame. Mohlo by prerušiť ukladanie výsledkov.
        try:
            proc.wait(timeout=45)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            stop_owned_process(proc, group=False)

        return INTERRUPTED


def load_resume_settings(args, manifest):
    """Prevezme nastavenia pôvodnej série z uloženého príkazu."""

    command = manifest["steps"][0]["command"]
    args.config = args.resume / "config.json"
    args.mode = manifest.get("mode", "benchmark")
    args.data = Path(command_value(command, "--data"))
    args.n = int(command_value(command, "--n"))
    args.reps = int(command_value(command, "--reps"))
    args.frameworks = command_value(command, "--only").split(",")
    args.bez_energie = "--power" not in command
    args.sample = command_value(command, "--sample")
    if args.sample:
        args.sample = Path(args.sample)

    args.dataset = command_value(command, "--dataset", "finqa")
    args.database = Path(command_value(command, "--database", str(args.database)))
    args.sql_now = command_value(command, "--sql-now")
    args.sql_timeout = float(command_value(command, "--sql-timeout", "5.0"))
    args.sql_max_rows = int(command_value(command, "--sql-max-rows", "10000"))


def check_finished_step(series, step):
    """Overí, že behy dokončeného kroku sú stále na disku."""

    for name in step["runs"]:
        if not (series / "behy" / name / "run.json").is_file():
            raise RuntimeError(f"Chýba uložený beh dokončeného bloku: {name}")


def reset_step(step):
    """Pripravi nedokonceny krok na zopakovanie. Ak uz bol spusteny, ulozi sa jeho stav do previous_attempts"""

    if step["status"] != "pending" or step.get("runs"):
        attempt = copy.deepcopy(step)
        attempt.pop("previous_attempts", None)
        if "previous_attempts" not in step:
            step["previous_attempts"] = []
        step["previous_attempts"].append(attempt)

    for field in ("started_at", "finished_at", "returncode", "problems"):
        step.pop(field, None)
    step["status"] = "pending"
    step["runs"] = []
    step["command"][0] = sys.executable


def prepare_resume(args):
    """Pripravi pokracovanie serie, overi, ze je konzistentna a vrati povodny a aktualny manifest."""

    series = args.resume
    original = json.loads((series / "seria.json").read_text())
    if not original["steps"] or not (series / "behy").is_dir():
        raise RuntimeError("Séria nemá platný plán alebo priečinok behov.")
    load_resume_settings(args, original)

    manifest = copy.deepcopy(original)
    restarted = []
    for step in manifest["steps"]:
        if step["status"] == "completed":
            check_finished_step(series, step)
        else:
            reset_step(step)
            restarted.append(step["block"])

    if "resumes" not in manifest:
        manifest["resumes"] = []
    manifest["resumes"].append(
        {
            "at": runner.iso(time.time()),
            "previous_status": original["status"],
            "restarted_blocks": restarted,
        }
    )
    manifest["status"] = "preparing"
    manifest["analysis_status"] = "pending"
    manifest.pop("error", None)
    manifest.pop("finished_at", None)

    return original, manifest


# ---------- Vykonanie plánu ----------


def save_manifest(path, manifest):
    """Ulozi seriu do JSON suboru, pouziva write_json_atomic, teda zapise do docasneho suboru a potom ho premenuje"""

    runner.write_json_atomic(str(path), manifest)


def check_run(path):
    """Skontroluje ulozeney beh, ci je dokonceny a obsahuje vsetky poziadavky. Vrati zoznam problemov, prazdny ak je vsetko v poriadku"""

    problems = []
    name = path.parent.name
    try:
        meta = json.loads(path.read_text())
        status = meta.get("status", {})
        if status.get("state") != "completed" or status.get("error_count"):
            problems.append(f"{name}: {status}")

        count = 0
        for line in (path.parent / "requests.jsonl").read_text().splitlines():
            if line.strip():
                count += 1

        if count == 0 or count != meta.get("dataset", {}).get("n"):
            problems.append(f"{name}: neúplný počet uložených požiadaviek ({count})")
    except (OSError, ValueError) as error:
        problems.append(str(error))

    return problems


def execute_plan(steps, run_dir, manifest, manifest_path, execute=None):
    """Spusti kroky merania a zapisuje priebežne stav do manifesta. Vrati 0, ak je vsetko hotove, 1 ak sa zastavilo na chybe, INTERRUPTED ak bolo prerusene"""

    if execute is None:
        execute = run_child

    for i in range(len(steps)):
        step = steps[i]
        if step["status"] == "completed":
            continue

        print(f'\n[{i + 1}/{len(steps)}] {step["name"]}', flush=True)
        before = set(run_dir.glob("*/run.json"))
        step["status"] = "running"
        step["started_at"] = runner.iso(time.time())
        save_manifest(manifest_path, manifest)

        code = execute(step["command"])

        # Nove behy su tie, ktore este neexistovali
        new_runs = sorted(set(run_dir.glob("*/run.json")) - before)
        step["runs"] = []
        problems = []
        if len(new_runs) != step["expected_runs"]:
            problems.append(
                f'Očakávaných behov {step["expected_runs"]}, uložených {len(new_runs)}'
            )

        for path in new_runs:
            step["runs"].append(path.parent.name)
            problems += check_run(path)

        step["returncode"] = code
        step["finished_at"] = runner.iso(time.time())
        step["problems"] = problems

        if code == INTERRUPTED:
            step["status"] = "interrupted"
        elif code != 0 or len(problems) > 0:
            step["status"] = "failed"
        else:
            step["status"] = "completed"

        save_manifest(manifest_path, manifest)

        if step["status"] != "completed":
            print(
                "Ďalšie merania sa zastavujú. Už uložené dáta sa vyhodnotia.",
                flush=True,
            )
            if code == INTERRUPTED:
                return INTERRUPTED

            return 1

    return 0


def print_plan(args, steps, analysis_command):
    """Vypise co bdue merane a ako sa spusti analyza.py"""

    sample_text = f"{args.n} otázok na beh"
    if args.sample:
        sample_text = "pevná vzorka"
    print(f"Plán: {count_expected_runs(steps)} behov, {sample_text}.", flush=True)

    selection = getattr(args, "booksql_selected", None)
    if selection:
        skipped = selection["skipped"] or "žiadne"
        print(
            f'BookSQL vzorka: {selection["order"]}, vynechané neinformatívne referencie: {skipped}',
            flush=True,
        )

    for step in steps:
        if step["status"] == "completed":
            print(f'  {step["name"]}: hotové, preskakujem', flush=True)
        elif args.dry_run:
            print(f'  {step["name"]}: {shlex.join(step["command"])}', flush=True)
        else:
            print(f'  {step["name"]}: {step["expected_runs"]} behov', flush=True)

    if args.dry_run:
        print("  analýza: " + shlex.join(analysis_command), flush=True)


def create_series(args, series, steps, config, sample_ids, output):
    """Vytvori precinok pre novu seriu, ulozi konfiguraciu a manifest. Vrati manifest."""

    (series / "behy").mkdir(parents=True)
    (series / "config.json").write_text(
        json.dumps(config, indent=2, ensure_ascii=False) + "\n"
    )

    seed = None
    if sample_ids is not None:
        seed = args.seed
        args.sample.write_text(json.dumps(sample_ids, indent=2) + "\n")

    manifest = {
        "series_id": series.name,
        "started_at": runner.iso(time.time()),
        "status": "preparing",
        "mode": args.mode,
        "sample_seed": seed,
        "steps": steps,
        "analysis_dir": str(output),
        "analysis_status": "pending",
    }

    if args.dataset == "booksql":
        manifest["dataset"] = args.dataset_metadata
        selection = getattr(args, "booksql_selected", None)
        if selection:
            # Zoznam ID je v sample.json, tu staci sposob vyberu
            selection = dict(selection)
            selection.pop("ids")
            manifest["sample_selection"] = selection

    return manifest


def run_measurements(frameworks, required, power, series, manifest):
    """Pripravi sluzby a spusti merania. Vráti návratový kód."""

    manifest_path = series / "seria.json"
    ollama = None
    awake = None
    code = 1

    try:
        awake = keep_awake()
        if "ollama" in required:
            ollama = ensure_ollama(frameworks["ollama"], series)
            validate_model(frameworks["ollama"])
        if power and os.geteuid() != 0:
            authorize_sudo()
        manifest["status"] = "running"
        code = execute_plan(manifest["steps"], series / "behy", manifest, manifest_path)
    except KeyboardInterrupt:
        code = INTERRUPTED
    except (OSError, RuntimeError, ValueError) as error:
        manifest["error"] = str(error)
        print(f"Chyba: {error}", file=sys.stderr)
    finally:
        stop_owned_process(ollama)
        stop_owned_process(awake, group=False)

        if code == INTERRUPTED:
            manifest["status"] = "interrupted"
        elif code != 0:
            manifest["status"] = "failed"
        else:
            manifest["status"] = "completed"
        manifest["finished_at"] = runner.iso(time.time())

        save_manifest(manifest_path, manifest)

    return code


def run_analysis(command, series, manifest):
    """Sprusti analyza.py nad ulozenymy behmi"""

    if len(list((series / "behy").glob("*/run.json"))) == 0:
        return 0
    code = 1
    manifest["analysis_status"] = "failed"

    try:
        code = run_child(command)
        if code == 0:
            manifest["analysis_status"] = "completed"
    except (OSError, ValueError, RuntimeError) as error:
        manifest["analysis_error"] = str(error)
    save_manifest(series / "seria.json", manifest)

    return code


def main(argv=None):
    """Najpv pripravi merani, potom ich spusti a nakoniec analyzuje"""
    args = arguments(argv)

    # 1. Načítanie a kontrola vstupov, zatiaľ sa nič nezapisuje
    manifest = None
    sample_ids = None
    try:
        if args.resume:
            original, manifest = prepare_resume(args)
        config, frameworks, required = check_config(args)
        if args.resume:
            if original.get("dataset") != getattr(args, "dataset_metadata", None):
                raise RuntimeError(
                    "Dataset alebo databáza sa od pôvodnej série zmenili; vytvor novú sériu."
                )
        else:
            sample_ids = benchmark_sample(args)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        RuntimeError,
        runner.booksql.sqlite3.Error,
    ) as error:
        print(f"Chyba vstupov: {error}", file=sys.stderr)
        return 1

    # 2. Zaplanuje seriu
    if args.resume:
        series = args.resume
        steps = manifest["steps"]
        output = Path(manifest["analysis_dir"])
    else:
        name = datetime.datetime.now().strftime("seria_%Y-%m-%d_%H%M%S_")
        name += uuid.uuid4().hex[
            :6
        ]  # nahodny identifikator, aby sa nezmazali predchadzajuce vysledky
        series = args.outdir / name
        if sample_ids is not None:
            args.sample = series / "sample.json"
        steps = build_plan(args, series / "behy", series / "config.json")
        output = ROOT / "analyza_out" / name
    if count_expected_runs(steps) == 0:
        print("Séria je už dokončená; nie je čo opakovať.")
        return 0

    analysis_command = [sys.executable, str(ROOT / "skripty/analyza.py")]
    analysis_command += ["--input", str(series / "behy"), "--out", str(output)]
    print_plan(args, steps, analysis_command)
    if args.dry_run:
        return 0

    # 3. Kontrola prostredia pocitaca
    power = False
    for step in steps:
        if step["status"] != "completed" and "--power" in step["command"]:
            power = True
    try:
        check_dependencies(frameworks, required, power)
        check_ac_power()
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        print(f"Kontrola prostredia zlyhala: {error}", file=sys.stderr)
        return 1

    # 4. Samotne meranie a nasledna analyza vysledkov
    if not args.resume:
        manifest = create_series(args, series, steps, config, sample_ids, output)
    save_manifest(series / "seria.json", manifest)
    code = run_measurements(frameworks, required, power, series, manifest)
    analysis_code = run_analysis(analysis_command, series, manifest)
    if code == 0:
        code = analysis_code

    print(
        f'\nSéria: {series}\nStav meraní: {manifest["status"]}\nAnalýza: {manifest["analysis_status"]}',
        flush=True,
    )
    if manifest["analysis_status"] == "completed":
        print(f'Súhrn: {output / "suhrn.csv"}', flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
