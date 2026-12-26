#!/usr/bin/env python3
"""Analýza uložených behov FinQA a BookSQL. Modely sa nespúšťajú, len sa čítajú výsledky."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

from datasety.finqa import evaluate, SCORING_VERSION
from datasety import booksql

ROOT = Path(__file__).resolve().parent.parent


# Stlpce z monitor.csv, z ktorých sa do súhrnu zapíše maximum
MEMORY_COLUMNS = [
    "proc_rss_mb",
    "sys_mem_mb",
    "gpu_mem_mb",
    "gpu_alloc_mb",
    "proc_footprint_mb",
    "proc_gpu_mem_mb",
]


# Metriky, z ktorých sa pri opakovaniach počíta priemer a smerodajná odchýlka
REPEATED_METRICS = [
    "cas_na_otazku_s",
    "cas_na_spravnu_striktne_s",
    "cas_na_spravnu_normalizovane_s",
    "ttft_median_s",
    "generovanie_tok_s",
    "energia_na_spravnu_striktne_J",
    "energia_nad_idle_na_spravnu_striktne_J",
    "pamat_modelu_mb",
    "pamat_modelu_po_nacitani_mb",
    "ram_hosta_mb",
]


def number(value):
    """Prevedie hodnotu na číslo. Ak chýba alebo nie je platná, vráti None."""

    try:
        value = float(value)
    except (ValueError, TypeError):
        return None

    # Nekonecno a NaN su pre Python cisla, ale pocitar sa s nimi neda
    if not math.isfinite(value):
        return None

    return value


def ratio(a, b):
    """Vydelí a / b. Ak niektorá hodnota chýba alebo je b nula, vrati None."""

    if a is None or not b:
        return None

    return a / b


def percentile(values, q):
    """Vypočita percentil, napriklad q=0.5 je medián a q=0.9 je P90."""

    if len(values) == 0:
        return None

    values = sorted(values)
    position = (len(values) - 1) * q
    lower = math.floor(position)
    upper = math.ceil(position)

    # Ak pozícia padne medzi dve hodnoty, vysledok sa medzi nimi dopočita
    return values[lower] + (values[upper] - values[lower]) * (position - lower)


def column_values(rows, column):
    """Vráti všetky platné čísla z jedného stĺpca."""

    values = []

    for row in rows:
        value = number(row.get(column))

        if value is not None:
            values.append(value)

    return values


def column_median(rows, column):
    """Medián jedného stlpca, alebo None, ak v ňom nie sú čísla."""

    values = column_values(rows, column)

    if len(values) == 0:
        return None

    return statistics.median(values)


def column_max(rows, column):
    """Najväčšia hodnota stĺpca, alebo None, ak v ňom nie sú čísla."""

    values = column_values(rows, column)

    if len(values) == 0:
        return None

    return max(values)


def samples_between(samples, start, end):
    """Vyberie vzorky monitora, ktoré vznikli medzi časmi start a end."""

    selected = []

    if start is None or end is None:
        return selected

    for row in samples:
        t = number(row.get("t"))

        if t is not None and start <= t <= end:
            selected.append(row)

    return selected


def merge_intervals(intervals):
    """Spojí prekrývajúce sa intervaly, aby sa ten istý čas nepočítal dvakrát."""

    result = []

    for start, end in sorted(intervals):
        if end <= start:
            continue

        if len(result) > 0 and start <= result[-1][1]:
            # Interval sa prekrýva s predchádzajúcim, preto ho len predĺžime
            previous_start, previous_end = result[-1]
            result[-1] = (previous_start, max(end, previous_end))
        else:
            result.append((start, end))

    return result


def total_length(intervals):
    """Sucet vsetkych casovych intervalov"""

    lengths = []

    for start, end in intervals:
        lengths.append(end - start)

    return sum(lengths)


def covered_parts(points, intervals, max_gap):
    """Nájde úseky medzi susednými vzorkami, ktoré patria do meraných intervalov.

    points je zoradený zoznam dvojíc (čas, hodnota). Úsek sa oreže na hranice
    intervalu. Ak je medzi vzorkami medzera väčšia ako max_gap, senzor vynechal
    a úsek sa nepoužije.
    Vráti zoznam štvoríc (prvá vzorka, druhá vzorka, začiatok úseku, koniec úseku).
    """

    parts = []
    first = 0

    for start, end in intervals:
        # Preskočíme vzorky, ktoré sú celé pred začiatkom intervalu
        while first + 1 < len(points) and points[first + 1][0] <= start:
            first += 1

        for i in range(first, len(points) - 1):
            time_a = points[i][0]
            time_b = points[i + 1][0]
            if time_a >= end:
                break

            left = max(time_a, start)
            right = min(time_b, end)
            if right > left and time_b - time_a <= max_gap:
                parts.append((points[i], points[i + 1], left, right))

    return parts


def finish_energy(energy, covered, duration):
    """Vráti (energia, pokrytie). Pri neuplnom pokryti vrati hodnotu None"""

    # Desatinné čísla nie sú úplne presné, preto povolíme nepatrný rozdiel
    complete = duration > 0 and abs(covered - duration) <= 1e-6

    if not complete:
        energy = None

    return energy, ratio(covered, duration)


def integrate_power(samples, intervals, max_gap):
    """Vypočíta energiu v jouloch z nameraneho vykonu (plocha pod krivkou). Medzi dvomi vzorkami sa výkon mení po priamke, plocha je preto lichobežník. Chýbajúce hodnoty sa nedopĺňajú nulou. Vráti (energia, pokrytie)."""

    # Slovník odstráni vzorky s rovnakým časom, senzor niekedy vráti starú hodnotu
    power_by_time = {}

    for row in samples:
        if "power_t" in row:
            t = number(row["power_t"])
        else:
            t = number(row.get("t"))
        power = number(row.get("power_w"))

        if t is not None and power is not None and power >= 0:
            power_by_time[t] = power

    points = sorted(power_by_time.items())

    intervals = merge_intervals(intervals)

    energy = 0.0
    covered = 0.0
    for point_a, point_b, left, right in covered_parts(points, intervals, max_gap):
        time_a, power_a = point_a
        time_b, power_b = point_b
        gap = time_b - time_a

        # Výkon na začiatku a na konci orezaného úseku
        power_left = power_a + (power_b - power_a) * (left - time_a) / gap
        power_right = power_a + (power_b - power_a) * (right - time_a) / gap
        energy += (power_left + power_right) * 0.5 * (right - left)
        covered += right - left

    return finish_energy(energy, covered, total_length(intervals))


def counter_energy(samples, intervals, max_gap):
    """Vypočíta energiu z počítadla NVIDIA (gpu_energy_j), ktoré stále narastá.

    Z každého úseku sa vezme pomerná časť prírastku počítadla. Ak počítadlo
    kleslo, úsek sa nepoužije. Vráti (energia, pokrytie).
    """

    energy_by_time = {}
    for row in samples:
        t = number(row.get("t"))
        value = number(row.get("gpu_energy_j"))
        if t is not None and value is not None:
            energy_by_time[t] = value

    points = sorted(energy_by_time.items())

    # Na rozdiel treba aspoň dva odpočty, na Macu počítadlo chýba úplne
    if len(points) < 2:
        return None, None

    intervals = merge_intervals(intervals)

    energy = 0.0
    covered = 0.0
    for point_a, point_b, left, right in covered_parts(points, intervals, max_gap):
        time_a, energy_a = point_a
        time_b, energy_b = point_b

        # Pocitadlo moze len rast, ked kleslo, znamena to ze sa vynulovalo
        if energy_b < energy_a:
            continue

        energy += (energy_b - energy_a) * (right - left) / (time_b - time_a)
        covered += right - left

    return finish_energy(energy, covered, total_length(intervals))


def idle_power(samples, inside, start, end):
    """Priemerný výkon v kľude. Prednosť má počítadlo energie pred vzorkami výkonu."""

    counter = []
    for row in inside:
        value = number(row.get("gpu_energy_j"))
        if value is not None:
            counter.append((number(row["t"]), value))

    if len(counter) >= 2:
        first_time, first_value = counter[0]
        last_time, last_value = counter[-1]
        if last_time > first_time and last_value >= first_value:

            # Watt je joule za sekundu
            return (last_value - first_value) / (last_time - first_time)

    powers = []
    for row in samples:
        # power_t je čas, kedy vzorka výkonu naozaj prišla zo senzora
        t = number(row.get("power_t") or row.get("t"))

        power = number(row.get("power_w"))

        if t is not None and start <= t <= end and power is not None:
            powers.append(power)

    if len(powers) == 0:
        return None

    return statistics.mean(powers)


def idle_baseline(meta, samples):
    """Zistí kľudový stav pred štartom servera: výkon a pamäť bez modelu.

    Nové behy majú na to samostatnú 5-sekundovú fázu. Pri starších behoch sa použijú
    vzorky pred načítaním modelu, z nich sa však berie len pamäť.
    """

    phases = meta.get("phases", {})
    start = number(phases.get("idle_start"))
    end = number(phases.get("idle_end"))

    result = {
        "idle_vykon_w": None,
        "idle_gpu_mem_mb": None,
        "idle_sys_mem_mb": None,
        "idle_zdroj": None,
    }

    if start is not None and end is not None and end > start:
        inside = samples_between(samples, start, end)
        result["idle_vykon_w"] = idle_power(samples, inside, start, end)
        result["idle_gpu_mem_mb"] = column_median(inside, "gpu_mem_mb")
        result["idle_sys_mem_mb"] = column_median(inside, "sys_mem_mb")
        result["idle_zdroj"] = "faza_idle"
        return result

    # Starší beh bez fázy idle
    load_start = number(phases.get("load_start"))
    before = []
    if load_start is not None:
        for row in samples:
            t = number(row.get("t"))

            if t is not None and t < load_start:
                before.append(row)

    result["idle_gpu_mem_mb"] = column_median(before, "gpu_mem_mb")
    result["idle_sys_mem_mb"] = column_median(before, "sys_mem_mb")

    if result["idle_gpu_mem_mb"] is not None or result["idle_sys_mem_mb"] is not None:
        result["idle_zdroj"] = (
            f"pred_startom_servera ({len(before)} vzoriek, bez výkonu)"
        )

    return result


def difference(value, base):
    """Rozdiel dvoch hodnôt, alebo None, ak niektorá chýba."""

    if value is None or base is None:
        return None

    return value - base


def model_memory(rows, idle, unified):
    """Vráti (pamäť modelu, spôsob merania, RAM hosta) v MiB. Hodnoty sa nesčítavajú.

    Mac (unified=True): pamäť celého systému mínus kľudový stav. Pamäť procesu sa
    použiť nedá, lebo nevidí váhy modelu uložené v GPU bufferoch.
    NVIDIA: VRAM procesov servera, ak chýba, tak VRAM karty mínus kľudový stav.
    RAM hosta je pamäť procesov servera. Obsahuje aj súbor GGUF namapovaný do pamäte,
    preto by súčet s VRAM započítal model dvakrát.
    """

    if unified:
        memory = difference(column_max(rows, "sys_mem_mb"), idle.get("idle_sys_mem_mb"))

        if memory is None:
            return None, None, None

        return memory, "system_nad_idle", None

    ram = column_max(rows, "proc_rss_mb")
    memory = column_max(rows, "proc_gpu_mem_mb")

    if memory is not None:
        return memory, "vram_procesu", ram

    # Údaj o procesoch chýba, použije sa celá karta mínus kľudový stav
    memory = difference(column_max(rows, "gpu_mem_mb"), idle.get("idle_gpu_mem_mb"))

    if memory is not None:
        return memory, "vram_karty_nad_idle", ram

    return None, None, ram


def load_run(path):
    """Načíta súbory jedneho behu. Vrati (metadáta, požiadavky, vzorky, upozornenia)."""

    meta = json.loads((path / "run.json").read_text())
    requests = []
    samples = []
    warnings = []

    request_path = path / "requests.jsonl"
    if request_path.exists():
        line_number = 0

        for line in request_path.read_text().splitlines():
            line_number += 1

            if not line.strip():
                continue

            # Prerušený beh môže mať posledný riadok zapísaný len z časti
            try:
                row = json.loads(line)

                if not isinstance(row, dict) or not row.get("question_id"):
                    raise ValueError("chýba question_id")

                requests.append(row)
            except (ValueError, TypeError) as error:
                warnings.append(
                    f"Neplatný riadok requests.jsonl {line_number}: {error}"
                )
    else:
        warnings.append("Chýba requests.jsonl")

    monitor_path = path / "monitor.csv"

    if monitor_path.exists():
        with monitor_path.open(newline="") as f:
            samples = list(csv.DictReader(f))

    return meta, requests, samples, warnings


def count_true(rows, key):
    """Spočíta riadky, ktore maju v danom stlpci True."""

    count = 0

    for row in rows:
        if row[key]:
            count += 1

    return count


def check_sql_scores(path, saved, requests):
    """Overí, že evaluation.json patrí k uloženým odpovediam. Inak vyvolá ValueError."""

    message = "Skóre nesedí s uloženými požiadavkami alebo verziou."
    if saved["requests_sha256"] != booksql.sha256(path / "requests.jsonl"):
        raise ValueError(message)
    if saved["scoring_version"] not in booksql.KNOWN_SCORING_VERSIONS:
        raise ValueError(message)

    scored_ids = []
    for score in saved["scores"]:
        scored_ids.append(score["question_id"])

    request_ids = []
    for row in requests:
        request_ids.append(row["question_id"])
    if scored_ids != request_ids:
        raise ValueError(message)

    for score in saved["scores"]:
        if type(score.get("correct_strict")) is not bool:
            raise ValueError(message)


def load_sql_scores(path, requests, warnings):
    """Nacita skore BookSQL z evaluation.json. Vrati (skore podľa ID otazky, verzia skórovania, či je vyhodnotenie platné)."""

    try:
        saved = json.loads((path / "evaluation.json").read_text())
        check_sql_scores(path, saved, requests)
    except (OSError, ValueError, KeyError, TypeError) as error:
        warnings.append(f"BookSQL vyhodnotenie chýba alebo je neplatné: {error}")
        return {}, None, False

    scores = {}
    for score in saved["scores"]:
        scores[score["question_id"]] = score

    version = saved["scoring_version"]
    if version != booksql.SCORING_VERSION:
        warnings.append(
            f"Staršie BookSQL skóre {version}: bez normalizácie literálov "
            "a bez filtra prázdnych referencií; neporovnávať s novými behmi"
        )

    return scores, version, True


def score_request(row, is_sql, sql_scores, variant):
    """Vráti skóre jednej odpovede."""

    if not is_sql:
        # FinQA sa vždy vyhodnotí znova z celej uloženej odpovede
        score = evaluate(row.get("raw_response"), row.get("gold_answer"), variant)
    elif row.get("question_id") in sql_scores:
        score = sql_scores[row["question_id"]]
    else:
        score = booksql.pending_score(row.get("raw_response"))
        score["correct_strict"] = False
        score["correct_normalised"] = False
        score["parse_status"] = "evaluation_missing"

    # Neuspešná požiadavka sa počita ako nespravna odpoveď
    if row.get("error"):
        score["correct_strict"] = False
        score["correct_normalised"] = False
        score["format_ok"] = False
        score["parsed_answer"] = None
        score["parse_status"] = "request_error"
        score["scale_only"] = False

    return score


def score_requests(requests, is_sql, sql_scores, variant):
    """Ku každej požiadavke prida skore. Pôvodné hodnoty ostanú ako recorded_*."""

    details = []

    for row in requests:
        detail = dict(row)
        detail["recorded_correct"] = row.get("correct")
        detail["recorded_parsed_answer"] = row.get("parsed_answer")
        detail.update(score_request(row, is_sql, sql_scores, variant))
        details.append(detail)

    return details


def check_question_ids(details, expected_ids):
    """Overi, že sa otázky neopakujú a sú presne tie, ktoré boli v pláne."""

    ids = []

    for row in details:
        ids.append(row.get("question_id"))

    if len(set(ids)) != len(ids):
        return False

    return expected_ids is None or ids == expected_ids


def request_times(details):
    """Vráti (trvania požiadaviek, intervaly od začiatku po koniec požiadavky)."""

    durations = []
    intervals = []

    for row in details:
        start = number(row.get("t_start"))
        end = number(row.get("t_end"))

        if start is not None and end is not None and end >= start:
            intervals.append((start, end))

        duration = number(row.get("total_s"))

        if duration is None:
            duration = difference(end, start)

        if duration is not None and duration >= 0:
            durations.append(duration)

    return durations, intervals


def whole_window(intervals):
    """Jeden interval od začiatku prvej po koniec poslednej požiadavky."""

    starts = []
    ends = []

    for start, end in intervals:
        starts.append(start)
        ends.append(end)

    return [(min(starts), max(ends))]


def valid_ttfts(details):
    """Časy do prvého tokenu pri úspešných požiadavkách."""

    values = []

    for row in details:
        ttft = number(row.get("ttft_s"))

        if not row.get("error") and ttft is not None and ttft >= 0:
            values.append(ttft)

    return values


def generation_data(details):
    """Vráti (počty tokenov, časy generovania) použiteľné na výpočet tok/s. Prvý token sa nepočíta, lebo jeho čas patrí do TTFT. Počet tokenov musí pochádzať zo servera, odhad by rýchlosť skreslil."""

    token_counts = []
    times = []

    for row in details:
        tokens = number(row.get("out_tokens"))
        ttft = number(row.get("ttft_s"))
        elapsed = number(row.get("total_s"))

        if row.get("error"):
            continue

        if row.get("token_source") not in ("usage", "timings", "ollama"):
            continue

        if tokens is None or ttft is None or elapsed is None:
            continue

        if tokens >= 1 and elapsed > ttft:
            token_counts.append(tokens - 1)
            times.append(elapsed - ttft)

    return token_counts, times


def measured_energy(samples, intervals, settings):
    """Vráti (energia, pokrytie, metóda). Počítadlo NVIDIA má prednosť pred výkonom."""

    # Medzera medzi vzorkami môže byť najviac trojnásobok bežného intervalu
    interval = number(settings.get("monitor_interval_s")) or 0.2
    max_gap = max(0.001, interval * 3)

    energy, coverage = counter_energy(samples, intervals, max_gap)
    if energy is not None:
        return energy, coverage, "nvml_pocitadlo"

    energy, coverage = integrate_power(samples, intervals, max_gap)
    if energy is not None:
        return energy, coverage, "integracia_vykonu"

    return None, coverage, None


def answer_warnings(details, settings):
    """Upozornenia na zapnute premyšľanie modelu a na orezané odpovede."""

    reasoning = False
    truncated = False

    for row in details:
        if row.get("reasoning_chars", 0):
            reasoning = True
        if row.get("finish_reason") == "length":
            truncated = True

    warnings = []
    if reasoning and settings.get("thinking") is False:
        warnings.append("Zaznamenané reasoning napriek thinking=false")
    if truncated:
        warnings.append("Niektoré odpovede boli orezané na max_tokens")

    return warnings


def add_memory(summary, meta, samples, intervals, idle, warnings):
    """Doplní do súhrnu maximá pamäte počas meraných požiadaviek a po načítaní modelu."""

    active = []
    bounds = merge_intervals(intervals)
    for row in samples:
        t = number(row.get("t"))

        if t is None:
            continue

        for start, end in bounds:
            if start <= t <= end:
                active.append(row)
                break

    for column in MEMORY_COLUMNS:
        summary["max_" + column] = column_max(active, column)

    # Čipy Apple maju spoločnu pamäť pre CPU aj GPU
    chip = meta.get("platform", {}).get("chip") or ""
    unified = chip.startswith("Apple")
    memory, method, ram = model_memory(active, idle, unified)

    summary["pamat_modelu_mb"] = memory
    summary["pamat_modelu_metoda"] = method
    summary["ram_hosta_mb"] = ram

    # Hodnota hneď po načítaní je najbližšie ku kľudovému stavu. Počas dlhého behu sa pamäť macOS mení aj kvôli iným programom.
    phases = meta.get("phases", {})
    loaded = samples_between(
        samples, number(phases.get("load_end")), number(phases.get("warmup_end"))
    )
    loaded_memory, _, loaded_ram = model_memory(loaded, idle, unified)
    summary["pamat_modelu_po_nacitani_mb"] = loaded_memory
    summary["ram_hosta_po_nacitani_mb"] = loaded_ram

    if unified and memory is not None and idle["idle_zdroj"] != "faza_idle":
        warnings.append(
            "Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne"
        )

    summary["max_gpu_mem_mb_nad_idle"] = difference(
        summary["max_gpu_mem_mb"], summary["idle_gpu_mem_mb"]
    )

    summary["max_sys_mem_mb_nad_idle"] = difference(
        summary["max_sys_mem_mb"], summary["idle_sys_mem_mb"]
    )

    if memory is None and len(active) > 0:
        warnings.append(
            "Pamäť modelu nedostupná (chýba kľudový stav alebo VRAM procesu)"
        )


def add_sql_summary(summary, details, evaluation_ok):
    """Doplní stĺpce, ktoré má iba BookSQL."""

    empty = 0
    all_null = 0
    sql_errors = 0

    for row in details:
        if row.get("gold_empty"):
            empty += 1
        if row.get("gold_all_null"):
            all_null += 1
        if row.get("parse_status") in ("invalid_sql", "execution_error"):
            sql_errors += 1

    summary["presnost_execution"] = None

    if evaluation_ok:
        summary["presnost_execution"] = summary["presnost_striktna"]

    summary["prazdne_referencne_vysledky"] = empty
    summary["referencne_vysledky_iba_null"] = all_null
    summary["sql_chyby"] = sql_errors

    # Bez platného vyhodnotenia nevieme, koľko odpovedí je správnych
    if not evaluation_ok:
        summary["presnost_striktna"] = None
        summary["presnost_normalizovana"] = None
        summary["cas_na_spravnu_striktne_s"] = None
        summary["cas_na_spravnu_normalizovane_s"] = None
        summary["energia_na_spravnu_striktne_J"] = None
        summary["energia_na_spravnu_normalizovane_J"] = None


def analyse_run(path):
    """Vyhodnotí jeden beh.  Vráti (metadáta, súhrn, odpovede so skóre, či sa beh môže použiť ako opakovanie)."""
    meta, requests, samples, warnings = load_run(path)
    settings = meta.get("settings", {})
    dataset = meta.get("dataset", {})
    is_sql = dataset.get("name") == "booksql"
    valid_lines = len(warnings) == 0 or warnings == ["Chýba requests.jsonl"]

    # 1. Skore odpovedí
    sql_scores = {}
    evaluation_ok = True
    scoring_version = SCORING_VERSION
    if is_sql:
        sql_scores, scoring_version, evaluation_ok = load_sql_scores(
            path, requests, warnings
        )
        if scoring_version is None:
            scoring_version = booksql.SCORING_VERSION

    sensor_errors = meta.get("monitor_diagnostics", {}).get("sensor_errors")
    if sensor_errors:
        warnings.append(
            "Chyby senzorov: " + json.dumps(sensor_errors, ensure_ascii=False)
        )
    if not is_sql and "decimal ratios" not in settings.get("system_prompt", ""):
        warnings.append(
            "Pôvodný prompt neurčuje desatinnú mierku percent; striktne skóre môže penalizovať správne percentá"
        )

    details = score_requests(
        requests, is_sql, sql_scores, settings.get("prompt_variant", "cot")
    )
    n = len(details)
    strict = count_true(details, "correct_strict")
    normalised = count_true(details, "correct_normalised")

    # 2. Kontrola, či je beh úplný
    expected = dataset.get("n")
    state = meta.get("status", {}).get("state", "unknown")

    if state == "running":
        state = "incomplete"
        warnings.append(
            "Stav running: beh môže stále bežať alebo bol tvrdo ukončený; neagreguje sa"
        )

    if expected != n:
        warnings.append(f"Počet uložených požiadaviek {n}, plánovaných {expected}")

    identity_ok = check_question_ids(details, dataset.get("question_ids"))
    if not identity_ok:
        warnings.append("ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou")

    # 3. Čas meraných požiadaviek
    durations, intervals = request_times(details)
    concurrent = settings.get("concurrency", 1) > 1
    if concurrent:
        # Súbežné požiadavky sa prekrývajú, preto sa berie celé okno merania
        if len(intervals) > 0:
            intervals = whole_window(intervals)

        total = total_length(intervals)
    else:
        total = sum(durations)

    if len(durations) != n:
        total = None
        warnings.append("Niektorým požiadavkám chýba trvanie")

    # 4. Energia
    energy, coverage, energy_method = measured_energy(samples, intervals, settings)

    if len(intervals) != n and not concurrent:
        energy = None
        energy_method = None

    idle = idle_baseline(meta, samples)
    above_idle = None
    if energy is not None and idle["idle_vykon_w"] is not None:
        active_time = total_length(merge_intervals(intervals))
        above_idle = energy - idle["idle_vykon_w"] * active_time

    if energy is None:
        warnings.append(
            "Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom"
        )

    # 5. Rýchlosť
    ttfts = valid_ttfts(details)
    token_counts, generation_times = generation_data(details)
    errors = 0
    truncated = 0
    for row in details:
        if row.get("error"):
            errors += 1
        if row.get("finish_reason") == "length":
            truncated += 1

    if len(token_counts) < n - errors:
        warnings.append(
            "Niektoré požiadavky nemajú použiteľné tokeny/časy; vynechané z tok/s"
        )

    warnings.extend(answer_warnings(details, settings))

    # 6. Súhrn, poradie kľúčov je aj poradie stĺpcov v suhrn.csv
    platform = meta.get("platform", {})
    framework = meta.get("framework", {})
    model = meta.get("model", {})
    cold_start = meta.get("cold_start", {})
    summary = {
        "beh": meta.get("run_id", path.name),
        "platforma": platform.get("slug"),
        "dataset": dataset.get("name", "finqa"),
        "metrika": "local_execution" if is_sql else "numeric_strict",
        "framework": framework.get("name"),
        "model": model.get("id"),
        "kvantizacia": model.get("quant"),
        "stav": state,
        "planovane": expected,
        "pokusy": n,
        "chyby": errors,
        "spravne_striktne": strict,
        "spravne_normalizovane": normalised,
        "presnost_striktna": ratio(strict, n),
        "presnost_normalizovana": ratio(normalised, n),
        "iba_zmena_mierky": normalised - strict,
        "podiel_format_ok": ratio(count_true(details, "format_ok"), n),
        "podiel_orezanych": ratio(truncated, n),
        "ttft_median_s": percentile(ttfts, 0.5),
        "ttft_p90_s": percentile(ttfts, 0.9),
        "generovanie_tok_s": ratio(sum(token_counts), sum(generation_times)),
        "tok_s_pocet_poz": len(token_counts),
        "cas_poziadaviek_s": total,
        "cas_na_otazku_s": ratio(total, n),
        "cas_na_spravnu_striktne_s": ratio(total, strict),
        "cas_na_spravnu_normalizovane_s": ratio(total, normalised),
        "energia_J": energy,
        "pokrytie_energie": coverage,
        "zdroj_vykonu": settings.get("power"),
        "energia_na_otazku_J": ratio(energy, n),
        "energia_na_spravnu_striktne_J": ratio(energy, strict),
        "energia_na_spravnu_normalizovane_J": ratio(energy, normalised),
        "energia_metoda": energy_method,
    }
    summary.update(idle)
    summary["energia_nad_idle_J"] = above_idle
    summary["energia_nad_idle_na_spravnu_striktne_J"] = ratio(above_idle, strict)
    summary["start_s"] = cold_start.get("load_time_s")
    summary["model_uz_nacitany"] = cold_start.get("model_already_loaded")
    summary["scoring_verzia"] = scoring_version
    add_memory(summary, meta, samples, intervals, idle, warnings)
    summary["upozornenia"] = "; ".join(warnings)
    if is_sql:
        add_sql_summary(summary, details, evaluation_ok)

    # Neúplný alebo poškodený beh sa nesmie spriemerovať s ostatnými
    eligible = (
        evaluation_ok
        and state == "completed"
        and expected == n
        and identity_ok
        and valid_lines
    )

    return meta, summary, details, eligible


def code_version(version):
    """Vráti hash meraného kódu, podľa ktorého sa párujú opakovania."""

    if version is None:
        version = {}

    if version.get("code_sha256"):
        return {"code_sha256": version["code_sha256"]}

    return {
        "sha256": version.get("sha256"),
        "scoring_sha256": version.get("scoring_sha256"),
        "booksql_sha256": version.get("booksql_sha256"),
    }


def group_key(meta):
    """Vytvorí kľúč skupiny. Rovnaký kľúč majú behy s rovnakým nastavením."""

    # Poradové číslo opakovania a poradie frameworkov sa medzi opakovaniami líšia
    settings = dict(meta.get("settings", {}))
    settings.pop("rep", None)
    settings.pop("reps", None)
    settings.pop("framework_order", None)

    # Percento batérie sa stále mení, zdroj napájania však v kľúči ostáva
    platform = dict(meta.get("platform") or {})
    platform.pop("battery_pct", None)

    fields = {
        "platform": platform,
        "framework": meta.get("framework"),
        "model": meta.get("model"),
        "dataset": meta.get("dataset"),
        "script_version": code_version(meta.get("script_version")),
        "settings": settings,
        "warmup_requests": meta.get("cold_start", {}).get("warmup_requests"),
    }
    text = json.dumps(fields, sort_keys=True)

    return hashlib.sha256(text.encode()).hexdigest()[:16]


def repetition_order(run):
    """Podľa čoho sa zoradia opakovania: číslo opakovania a čas spustenia."""

    meta = run[0]

    return meta.get("settings", {}).get("rep", 1), meta.get("started_at", "")


def count_different_answers(group):
    """Počet otázok, pri ktorých sa odpoveď niektorého opakovania líši od prvého."""

    first_answers = {}
    for row in group[0][2]:
        first_answers[row["question_id"]] = row.get("raw_response")

    different = set()
    for meta, summary, details, eligible in group[1:]:
        for row in details:
            question_id = row["question_id"]
            if first_answers.get(question_id) != row.get("raw_response"):
                different.add(question_id)

    return len(different)


def aggregate(runs):
    """Spojí opakovania rovnakého merania a vypočíta priemer a smerodajnú odchýlku."""

    groups = {}
    for run in runs:
        meta, summary, details, eligible = run

        # Neúplné behy do priemeru nepatria
        if not eligible:
            continue

        key = group_key(meta)
        if key not in groups:
            groups[key] = []

        groups[key].append(run)

    output = []
    for key, group in groups.items():
        group.sort(key=repetition_order)
        first = group[0][1]
        row = {
            "skupina": key,
            "framework": first["framework"],
            "platforma": first["platforma"],
            "dataset": first["dataset"],
            "metrika": first["metrika"],
            "model": first["model"],
            "pocet_behov": len(group),
            "presnost_striktna_prvy_beh": first["presnost_striktna"],
            "presnost_normalizovana_prvy_beh": first["presnost_normalizovana"],
            "otazky_s_rozdielnou_odpovedou": count_different_answers(group),
        }

        for metric in REPEATED_METRICS:
            values = []
            for meta, summary, details, eligible in group:
                if summary[metric] is not None:
                    values.append(summary[metric])

            mean = None
            deviation = None
            if len(values) > 0:
                mean = statistics.mean(values)

            if len(values) > 1:  # z jednej hodnoty sa odchýlka vypočítať nedá
                deviation = statistics.stdev(values)

            row[metric + "_n"] = len(values)
            row[metric + "_priemer"] = mean
            row[metric + "_sd"] = deviation
        output.append(row)

    return output


def category_rows(runs):
    """Presnosť každého behu zvlášť podľa kategórie otázok."""

    output = []
    for meta, summary, details, eligible in runs:
        by_category = {}
        for row in details:
            category = row.get("category") or "unknown"

            if category not in by_category:
                by_category[category] = []

            by_category[category].append(row)

        for category in sorted(by_category):
            rows = by_category[category]
            output.append(
                {
                    "beh": summary["beh"],
                    "kategoria": category,
                    "pokusy": len(rows),
                    "presnost_striktna": count_true(rows, "correct_strict") / len(rows),
                    "presnost_normalizovana": count_true(rows, "correct_normalised")
                    / len(rows),
                }
            )

    return output


def audit_rows(runs):
    """Všetky odpovede zo všetkých behov, aby sa dalo skontrolovať skóre."""

    output = []
    for meta, summary, details, eligible in runs:
        for detail in details:
            row = {"beh": summary["beh"]}
            row.update(detail)
            output.append(row)

    return output


def write_csv(path, rows):
    """Zapíše zoznam slovníkov do CSV. Behy môžu mať rôzne stlpce, preto sa spoja."""

    columns = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)

    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def matches_filter(summary, args):
    """Zistí, či beh vyhovuje filtrom z príkazového riadka."""

    if args.platform and summary["platforma"] != args.platform:
        return False
    if args.framework and summary["framework"] != args.framework:
        return False
    if args.model and summary["model"] != args.model:
        return False

    return True


def print_results(runs, failures, out):
    """Vypíše krátky prehľad behov a upozornení do terminálu."""

    print(
        f"Analyzovaných behov: {len(runs)}; nečitateľných: {len(failures)}. Výstupy: {out}"
    )

    for meta, summary, details, eligible in runs:
        print(
            f"  {summary['beh']} {summary['stav']}: striktne {summary['spravne_striktne']}/{summary['pokusy']}, "
            f"normalizované {summary['spravne_normalizovane']}/{summary['pokusy']}"
        )

        if summary["upozornenia"]:
            print(f"    ⚠ {summary['upozornenia']}")

    for failure in failures:
        print(f"  ⚠ Nečitateľný beh: {failure}")


def main():
    """Analyzuje všetky behy v zadanom priečinku a uloží štyri CSV súbory."""

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, default=ROOT / "vysledky")
    ap.add_argument("--out", type=Path, default=ROOT / "analyza_out")
    ap.add_argument("--platform")
    ap.add_argument("--framework")
    ap.add_argument("--model")
    args = ap.parse_args()

    runs = []
    failures = []
    for path in sorted(args.input.rglob("run.json")):
        # Jeden poškodený beh nesmie zastaviť analýzu ostatných
        try:
            run = analyse_run(path.parent)
        except (OSError, ValueError, TypeError, KeyError) as error:
            failures.append(f"{path.parent.name}: {error}")
            continue
        if matches_filter(run[1], args):
            runs.append(run)

    summaries = []
    for meta, summary, details, eligible in runs:
        summaries.append(summary)

    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "suhrn.csv", summaries)
    write_csv(args.out / "opakovania.csv", aggregate(runs))
    write_csv(args.out / "audit_odpovedi.csv", audit_rows(runs))
    write_csv(args.out / "kategorie.csv", category_rows(runs))
    print_results(runs, failures, args.out)


if __name__ == "__main__":
    main()
