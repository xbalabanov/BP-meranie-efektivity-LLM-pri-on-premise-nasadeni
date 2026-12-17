#!/usr/bin/env python3
"""Offline analýza nemenných behov FinQA. Iba štandardná knižnica."""
import argparse
import bisect
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

from datasety.finqa import evaluate, SCORING_VERSION
from datasety import booksql

ROOT = Path(__file__).resolve().parent.parent


def number(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (ValueError, TypeError):
        return None


def ratio(a, b):
    return a / b if b else None


def percentile(values, q):
    values = sorted(values)
    if not values:
        return None
    pos = (len(values) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def merge_intervals(intervals):
    result = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def integrate_power(samples, intervals, max_gap):
    """Piecewise-linear integration, clipped at boundaries; no extrapolation.

    Returns (joules or None unless fully covered, covered fraction). Duplicate
    sensor timestamps are collapsed; missing/stale telemetry never becomes zero.
    """
    points = {}
    for row in samples:
        stamp = number(row.get('power_t') if 'power_t' in row else row.get('t'))
        power = number(row.get('power_w'))
        if stamp is not None and power is not None and power >= 0:
            points[stamp] = power
    points = sorted(points.items())
    intervals = merge_intervals(intervals)
    duration = sum(b - a for a, b in intervals)
    energy = covered = 0.0
    times = [p[0] for p in points]
    for start, end in intervals:
        index = max(0, bisect.bisect_right(times, start) - 1)
        for i in range(index, len(points) - 1):
            a, pa = points[i]
            b, pb = points[i + 1]
            if a >= end:
                break
            left, right = max(a, start), min(b, end)
            if right <= left or b - a > max_gap:
                continue
            pl = pa + (pb - pa) * (left - a) / (b - a)
            pr = pa + (pb - pa) * (right - a) / (b - a)
            energy += (pl + pr) * .5 * (right - left)
            covered += right - left
    coverage = ratio(covered, duration)
    complete = duration > 0 and abs(covered - duration) <= 1e-6
    return (energy if complete else None), coverage


def counter_energy(samples, intervals, max_gap):
    """Energia z kumulatívneho počítadla (NVML gpu_energy_j), lineárne medzi vzorkami.

    Rovnaké pravidlá ako integrate_power: orezanie na hranice, bez extrapolácie,
    medzera > max_gap alebo pokles počítadla = nepokrytý úsek, neúplné pokrytie = None.
    """
    points = {}
    for row in samples:
        stamp, value = number(row.get('t')), number(row.get('gpu_energy_j'))
        if stamp is not None and value is not None:
            points[stamp] = value
    points = sorted(points.items())
    if len(points) < 2:
        return None, None
    intervals = merge_intervals(intervals)
    duration = sum(b - a for a, b in intervals)
    energy = covered = 0.0
    times = [p[0] for p in points]
    for start, end in intervals:
        index = max(0, bisect.bisect_right(times, start) - 1)
        for i in range(index, len(points) - 1):
            a, ea = points[i]
            b, eb = points[i + 1]
            if a >= end:
                break
            left, right = max(a, start), min(b, end)
            if right <= left or b - a > max_gap or eb < ea:
                continue
            energy += (eb - ea) * (right - left) / (b - a)
            covered += right - left
    coverage = ratio(covered, duration)
    complete = duration > 0 and abs(covered - duration) <= 1e-6
    return (energy if complete else None), coverage


def idle_baseline(meta, samples):
    """Kľudový stav pred štartom servera: výkon a pamäť bez modelu.

    Nové behy majú fázu idle (5 s). Staršie behy majú pred load_start zvyčajne
    jednu vzorku monitora – použije sa pre pamäť, výkon z nej spoľahlivý nie je.
    """
    phases = meta.get('phases', {})
    a, b = number(phases.get('idle_start')), number(phases.get('idle_end'))
    result = {'idle_vykon_w': None, 'idle_gpu_mem_mb': None, 'idle_sys_mem_mb': None,
              'idle_zdroj': None}
    if a is None or b is None or b <= a:
        load = number(phases.get('load_start'))
        before = [r for r in samples if number(r.get('t')) is not None and number(r['t']) < load] \
            if load is not None else []
        for key, column in (('idle_gpu_mem_mb', 'gpu_mem_mb'), ('idle_sys_mem_mb', 'sys_mem_mb')):
            values = [number(r.get(column)) for r in before]
            values = [v for v in values if v is not None]
            result[key] = statistics.median(values) if values else None
        if result['idle_sys_mem_mb'] is not None or result['idle_gpu_mem_mb'] is not None:
            result['idle_zdroj'] = f'pred_startom_servera ({len(before)} vzoriek, bez výkonu)'
        return result
    result['idle_zdroj'] = 'faza_idle'
    inside = [r for r in samples if (number(r.get('t')) or -1) >= a and number(r.get('t')) <= b]
    counter = [(number(r['t']), number(r.get('gpu_energy_j'))) for r in inside
               if number(r.get('gpu_energy_j')) is not None]
    if len(counter) >= 2 and counter[-1][0] > counter[0][0] and counter[-1][1] >= counter[0][1]:
        result['idle_vykon_w'] = (counter[-1][1] - counter[0][1]) / (counter[-1][0] - counter[0][0])
    else:
        powers = [number(r.get('power_w')) for r in samples
                  if a <= (number(r.get('power_t') or r.get('t')) or -1) <= b]
        powers = [v for v in powers if v is not None]
        result['idle_vykon_w'] = statistics.mean(powers) if powers else None
    for key, column in (('idle_gpu_mem_mb', 'gpu_mem_mb'), ('idle_sys_mem_mb', 'sys_mem_mb')):
        values = [number(r.get(column)) for r in inside]
        values = [v for v in values if v is not None]
        result[key] = statistics.median(values) if values else None
    return result


def model_memory(rows, idle, unified):
    """Pamäť, ktorú zaberá model na akcelerátore, a RAM hosta (MiB) – zvlášť, nesčítavajú sa.

    Vracia (pamäť modelu, metóda, RAM hosta). Unified memory (Apple): pamäť systému
    nad kľudovým stavom; procesové metriky (RSS, phys_footprint) nevidia váhy v GPU
    bufferoch namapovaných zo súboru (overené 9. 12. 2026: footprint ~1,8 GB pri 5 GB
    modeli), RAM hosta sa preto zvlášť neuvádza. Samostatná GPU: VRAM procesov servera
    z NVML, inak VRAM karty nad idle; RAM hosta = RSS procesov servera. RSS obsahuje aj
    stránky GGUF namapovaného cez mmap – počas načítania až veľkosť modelu, preto by
    súčet RSS + VRAM model započítal dvakrát.
    """
    def peak(values):
        values = [v for v in values if v is not None]
        return max(values) if values else None
    if unified:
        base = idle.get('idle_sys_mem_mb')
        if base is None:
            return None, None, None
        value = peak(number(r.get('sys_mem_mb')) - base for r in rows if number(r.get('sys_mem_mb')) is not None)
        return value, 'system_nad_idle' if value is not None else None, None
    ram = peak(number(r.get('proc_rss_mb')) for r in rows)
    vram = peak(number(r.get('proc_gpu_mem_mb')) for r in rows)
    if vram is not None:
        return vram, 'vram_procesu', ram
    base = idle.get('idle_gpu_mem_mb')
    if base is not None:
        vram = peak(number(r.get('gpu_mem_mb')) - base for r in rows if number(r.get('gpu_mem_mb')) is not None)
        if vram is not None:
            return vram, 'vram_karty_nad_idle', ram
    return None, None, ram


def load_run(path):
    meta = json.loads((path / 'run.json').read_text())
    warnings, requests, samples = [], [], []
    request_path = path / 'requests.jsonl'
    if request_path.exists():
        for i, line in enumerate(request_path.read_text().splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or not row.get('question_id'):
                    raise ValueError('chýba question_id')
                requests.append(row)
            except (ValueError, TypeError) as error:
                warnings.append(f'Neplatný riadok requests.jsonl {i}: {error}')
    else:
        warnings.append('Chýba requests.jsonl')
    if (path / 'monitor.csv').exists():
        with (path / 'monitor.csv').open(newline='') as f:
            samples = list(csv.DictReader(f))
    return meta, requests, samples, warnings


def analyse_run(path):
    meta, requests, samples, warnings = load_run(path)
    settings = meta.get('settings', {})
    is_sql = meta.get('dataset', {}).get('name') == 'booksql'
    sql_scores, evaluation_ok, sql_version = {}, True, None
    if is_sql:
        try:
            saved = json.loads((path / 'evaluation.json').read_text())
            entries = saved['scores']
            if (saved['requests_sha256'] != booksql.sha256(path / 'requests.jsonl')
                    or saved['scoring_version'] not in booksql.KNOWN_SCORING_VERSIONS
                    or [s['question_id'] for s in entries] != [r['question_id'] for r in requests]
                    or any(type(s.get('correct_strict')) is not bool for s in entries)):
                raise ValueError('Skóre nesedí s uloženými požiadavkami alebo verziou.')
            sql_scores = {s['question_id']: s for s in entries}
            sql_version = saved['scoring_version']
            if sql_version != booksql.SCORING_VERSION:
                warnings.append(f'Staršie BookSQL skóre {sql_version}: bez normalizácie literálov '
                                'a bez filtra prázdnych referencií; neporovnávať s novými behmi')
        except (OSError, ValueError, KeyError, TypeError) as error:
            evaluation_ok = False
            warnings.append(f'BookSQL vyhodnotenie chýba alebo je neplatné: {error}')
    if meta.get('monitor_diagnostics', {}).get('sensor_errors'):
        warnings.append('Chyby senzorov: ' + json.dumps(meta['monitor_diagnostics']['sensor_errors'], ensure_ascii=False))
    if not is_sql and 'decimal ratios' not in settings.get('system_prompt', ''):
        warnings.append('Pôvodný prompt neurčuje desatinnú mierku percent; striktne skóre môže penalizovať správne percentá')
    details = []
    for row in requests:
        if is_sql:
            scoring = sql_scores.get(row.get('question_id')) or {
                **booksql.pending_score(row.get('raw_response')), 'correct_strict': False,
                'correct_normalised': False, 'parse_status': 'evaluation_missing'}
        else:
            scoring = evaluate(row.get('raw_response'), row.get('gold_answer'), settings.get('prompt_variant', 'cot'))
        if row.get('error'):
            scoring.update(correct_strict=False, correct_normalised=False, format_ok=False,
                           parsed_answer=None, parse_status='request_error', scale_only=False)
        details.append({**row, 'recorded_correct': row.get('correct'),
                        'recorded_parsed_answer': row.get('parsed_answer'), **scoring})
    n = len(details)
    strict = sum(r['correct_strict'] for r in details)
    normalised = sum(r['correct_normalised'] for r in details)
    expected = meta.get('dataset', {}).get('n')
    state = meta.get('status', {}).get('state', 'unknown')
    if state == 'running':
        state = 'incomplete'
        warnings.append('Stav running: beh môže stále bežať alebo bol tvrdo ukončený; neagreguje sa')
    if expected != n:
        warnings.append(f'Počet uložených požiadaviek {n}, plánovaných {expected}')
    ids = [r.get('question_id') for r in details]
    expected_ids = meta.get('dataset', {}).get('question_ids')
    identity_ok = len(set(ids)) == len(ids) and (expected_ids is None or ids == expected_ids)
    if not identity_ok:
        warnings.append('ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou')
    durations, intervals = [], []
    for row in details:
        a, b = number(row.get('t_start')), number(row.get('t_end'))
        if a is not None and b is not None and b >= a:
            intervals.append((a, b))
        duration = number(row.get('total_s'))
        if duration is None and a is not None and b is not None:
            duration = b - a
        if duration is not None and duration >= 0:
            durations.append(duration)
    concurrent = settings.get('concurrency', 1) > 1
    if concurrent and intervals:
        intervals = [(min(a for a, b in intervals), max(b for a, b in intervals))]
    total = sum(b - a for a, b in intervals) if concurrent else sum(durations)
    if len(durations) != n:
        total = None
        warnings.append('Niektorým požiadavkám chýba trvanie')
    strict_time = ratio(total, strict) if total is not None else None
    norm_time = ratio(total, normalised) if total is not None else None
    gap = max(.001, (number(settings.get('monitor_interval_s')) or .2) * 3)
    energy, coverage = integrate_power(samples, intervals, gap)
    energy_method = 'integracia_vykonu' if energy is not None else None
    counted, counted_coverage = counter_energy(samples, intervals, gap)
    if counted is not None:                    # počítadlo NVML má prednosť pred vzorkami výkonu
        energy, coverage, energy_method = counted, counted_coverage, 'nvml_pocitadlo'
    if len(intervals) != n and not concurrent:
        energy = energy_method = None
    idle = idle_baseline(meta, samples)
    active_s = sum(b - a for a, b in merge_intervals(intervals))
    above_idle = (energy - idle['idle_vykon_w'] * active_s
                  if energy is not None and idle['idle_vykon_w'] is not None else None)
    if energy is None:
        warnings.append('Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom')
    ttfts = [number(r.get('ttft_s')) for r in details if not r.get('error')]
    ttfts = [t for t in ttfts if t is not None and t >= 0]
    valid_tokens = []
    for row in details:
        tokens, ttft, elapsed = (number(row.get(k)) for k in ('out_tokens', 'ttft_s', 'total_s'))
        if (not row.get('error') and row.get('token_source') in ('usage', 'timings', 'ollama')
                and tokens is not None and tokens >= 1 and ttft is not None
                and elapsed is not None and elapsed > ttft):
            valid_tokens.append((tokens - 1, elapsed - ttft))
    if len(valid_tokens) < sum(not r.get('error') for r in details):
        warnings.append('Niektoré požiadavky nemajú použiteľné tokeny/časy; vynechané z tok/s')
    if any(r.get('reasoning_chars', 0) for r in details) and settings.get('thinking') is False:
        warnings.append('Zaznamenané reasoning napriek thinking=false')
    if any(r.get('finish_reason') == 'length' for r in details):
        warnings.append('Niektoré odpovede boli orezané na max_tokens')
    fw, model, platform = (meta.get(k, {}) for k in ('framework', 'model', 'platform'))
    summary = {
        'beh': meta.get('run_id', path.name), 'platforma': platform.get('slug'),
        'dataset': meta.get('dataset', {}).get('name', 'finqa'),
        'metrika': 'local_execution' if is_sql else 'numeric_strict',
        'framework': fw.get('name'), 'model': model.get('id'), 'kvantizacia': model.get('quant'),
        'stav': state, 'planovane': expected, 'pokusy': n,
        'chyby': sum(bool(r.get('error')) for r in details),
        'spravne_striktne': strict, 'spravne_normalizovane': normalised,
        'presnost_striktna': ratio(strict, n), 'presnost_normalizovana': ratio(normalised, n),
        'iba_zmena_mierky': normalised - strict,
        'podiel_format_ok': ratio(sum(r['format_ok'] for r in details), n),
        'podiel_orezanych': ratio(sum(r.get('finish_reason') == 'length' for r in details), n),
        'ttft_median_s': percentile(ttfts, .5), 'ttft_p90_s': percentile(ttfts, .9),
        'generovanie_tok_s': ratio(sum(x for x, y in valid_tokens), sum(y for x, y in valid_tokens)),
        'tok_s_pocet_poz': len(valid_tokens), 'cas_poziadaviek_s': total,
        'cas_na_otazku_s': ratio(total, n) if total is not None else None,
        'cas_na_spravnu_striktne_s': strict_time, 'cas_na_spravnu_normalizovane_s': norm_time,
        'energia_J': energy, 'pokrytie_energie': coverage, 'zdroj_vykonu': settings.get('power'),
        'energia_na_otazku_J': ratio(energy, n) if energy is not None else None,
        'energia_na_spravnu_striktne_J': ratio(energy, strict) if energy is not None else None,
        'energia_na_spravnu_normalizovane_J': ratio(energy, normalised) if energy is not None else None,
        'energia_metoda': energy_method, **idle, 'energia_nad_idle_J': above_idle,
        'energia_nad_idle_na_spravnu_striktne_J': ratio(above_idle, strict) if above_idle is not None else None,
        'start_s': meta.get('cold_start', {}).get('load_time_s'),
        'model_uz_nacitany': meta.get('cold_start', {}).get('model_already_loaded'),
        'scoring_verzia': (sql_version or booksql.SCORING_VERSION) if is_sql else SCORING_VERSION,
    }
    bounds = merge_intervals(intervals)
    starts = [a for a, b in bounds]
    active = []
    for row in samples:
        t = number(row.get('t'))
        i = bisect.bisect_right(starts, t) - 1 if t is not None else -1
        if i >= 0 and t <= bounds[i][1]:
            active.append(row)
    for key in ('proc_rss_mb', 'sys_mem_mb', 'gpu_mem_mb', 'gpu_alloc_mb',
                'proc_footprint_mb', 'proc_gpu_mem_mb'):
        vals = [number(s.get(key)) for s in active]
        summary['max_' + key] = max((v for v in vals if v is not None), default=None)
    unified = str(platform.get('chip') or '').startswith('Apple')
    summary['pamat_modelu_mb'], summary['pamat_modelu_metoda'], summary['ram_hosta_mb'] = \
        model_memory(active, idle, unified)
    # Hneď po načítaní (do konca warm-upu): najbližšie k baseline, najmenej ovplyvnené
    # driftom pamäte macOS počas dlhého behu (v 14-min behoch kolísanie až ~2 GB).
    phases = meta.get('phases', {})
    a, b = number(phases.get('load_end')), number(phases.get('warmup_end'))
    loaded = [r for r in samples if a is not None and b is not None
              and number(r.get('t')) is not None and a <= number(r['t']) <= b]
    summary['pamat_modelu_po_nacitani_mb'], _, summary['ram_hosta_po_nacitani_mb'] = \
        model_memory(loaded, idle, unified)
    if unified and idle.get('idle_zdroj', '') and idle['idle_zdroj'] != 'faza_idle' \
            and summary['pamat_modelu_mb'] is not None:
        warnings.append('Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne')
    for key, idle_key in (('gpu_mem_mb', 'idle_gpu_mem_mb'), ('sys_mem_mb', 'idle_sys_mem_mb')):
        peak, base = summary['max_' + key], summary[idle_key]
        summary[f'max_{key}_nad_idle'] = peak - base if peak is not None and base is not None else None
    if summary['pamat_modelu_mb'] is None and active:
        warnings.append('Pamäť modelu nedostupná (chýba kľudový stav alebo VRAM procesu)')
    summary['upozornenia'] = '; '.join(warnings)
    if is_sql:
        summary['presnost_execution'] = ratio(strict, n) if evaluation_ok else None
        summary['prazdne_referencne_vysledky'] = sum(r.get('gold_empty', False) for r in details)
        summary['referencne_vysledky_iba_null'] = sum(r.get('gold_all_null', False) for r in details)
        summary['sql_chyby'] = sum(r.get('parse_status') in ('invalid_sql', 'execution_error') for r in details)
        if not evaluation_ok:
            for key in ('presnost_striktna', 'presnost_normalizovana', 'cas_na_spravnu_striktne_s',
                        'cas_na_spravnu_normalizovane_s', 'energia_na_spravnu_striktne_J',
                        'energia_na_spravnu_normalizovane_J'):
                summary[key] = None
    eligible = evaluation_ok and state == 'completed' and expected == n and identity_ok and not any('Neplatný riadok' in w for w in warnings)
    return meta, summary, details, eligible


def code_version(version):
    """Verzia kódu na párovanie opakovaní: hash meraného kódu, nie git commit.

    Commit dokumentácie či výsledkov kód nemení, preto opakovania nerozdelí. Zmeny konfigurácie
    zachytávajú polia framework a settings. Staršie behy (bez code_sha256) sa párujú podľa
    hashov compare_frameworks.py, finqa.py a booksql.py.
    """
    version = version or {}
    if version.get('code_sha256'):
        return {'code_sha256': version['code_sha256']}
    return {k: version.get(k) for k in ('sha256', 'scoring_sha256', 'booksql_sha256')}


def group_key(meta):
    settings = {k: v for k, v in meta.get('settings', {}).items() if k not in ('rep', 'reps', 'framework_order')}
    fields = {k: meta.get(k) for k in ('platform', 'framework', 'model', 'dataset')}
    fields['script_version'] = code_version(meta.get('script_version'))
    # Battery percentage is a snapshot; power source remains part of the key.
    fields['platform'] = {k: v for k, v in (fields['platform'] or {}).items() if k != 'battery_pct'}
    fields['settings'] = settings
    fields['warmup_requests'] = meta.get('cold_start', {}).get('warmup_requests')
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()[:16]


def aggregate(runs):
    groups = {}
    for meta, summary, details, eligible in runs:
        if eligible:
            groups.setdefault(group_key(meta), []).append((meta, summary, details))
    output = []
    for key, group in groups.items():
        group.sort(key=lambda item: (item[0].get('settings', {}).get('rep', 1), item[0].get('started_at', '')))
        first = group[0][1]
        row = {'skupina': key, 'framework': first['framework'], 'platforma': first['platforma'],
               'dataset': first['dataset'], 'metrika': first['metrika'],
               'model': first['model'], 'pocet_behov': len(group),
               'presnost_striktna_prvy_beh': first['presnost_striktna'],
               'presnost_normalizovana_prvy_beh': first['presnost_normalizovana']}
        baseline = {r['question_id']: r.get('raw_response') for r in group[0][2]}
        row['otazky_s_rozdielnou_odpovedou'] = len({r['question_id'] for _, _, rs in group[1:] for r in rs
                                                   if baseline.get(r['question_id']) != r.get('raw_response')})
        for metric in ('cas_na_otazku_s', 'cas_na_spravnu_striktne_s', 'cas_na_spravnu_normalizovane_s',
                       'ttft_median_s', 'generovanie_tok_s', 'energia_na_spravnu_striktne_J',
                       'energia_nad_idle_na_spravnu_striktne_J', 'pamat_modelu_mb',
                       'pamat_modelu_po_nacitani_mb', 'ram_hosta_mb'):
            values = [s[metric] for _, s, _ in group if s[metric] is not None]
            row[metric + '_n'] = len(values)
            row[metric + '_priemer'] = statistics.mean(values) if values else None
            row[metric + '_sd'] = statistics.stdev(values) if len(values) > 1 else None
        output.append(row)
    return output


def write_csv(path, rows):
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def display(value):
    if value is None:
        return '—'
    if isinstance(value, float):
        return f'{value:.4f}'
    return str(value).replace('|', '\\|').replace('\n', ' ')


def legacy_summary(directory):
    """Old CSVs lack TTFT/monitoring and often truncate text; use recorded scores."""
    output = []
    for path in sorted(directory.glob('vysledky_*.csv')):
        with path.open(newline='') as f:
            rows = list(csv.DictReader(f))
        correct = sum(r.get('correct', '').lower() == 'true' for r in rows)
        total = sum(number(r.get('total_s')) or 0 for r in rows)
        gen = sum(number(r.get('gen_s')) or 0 for r in rows)
        tokens = sum(number(r.get('output_tokens')) or 0 for r in rows)
        output.append({'subor': path.name, 'otazky': len(rows), 'spravne_povodne': correct,
                       'presnost_povodna': ratio(correct, len(rows)), 'cas_na_otazku_s': ratio(total, len(rows)),
                       'cas_na_spravnu_s': ratio(total, correct), 'generovanie_server_tok_s': ratio(tokens, gen),
                       'poznamka': 'Pôvodné skóre a časy servera; bez TTFT/energie, neagreguje sa s novým formátom'})
    return output


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--input', type=Path, default=ROOT / 'vysledky')
    ap.add_argument('--out', type=Path, default=ROOT / 'analyza_out')
    ap.add_argument('--platform')
    ap.add_argument('--framework')
    ap.add_argument('--model')
    ap.add_argument('--legacy', type=Path, help='Voliteľný priečinok so septembrovými CSV')
    args = ap.parse_args()
    runs, failures = [], []
    for path in sorted(args.input.rglob('run.json')):
        try:
            run = analyse_run(path.parent)
        except (OSError, ValueError, TypeError, KeyError) as error:
            failures.append(f'{path.parent.name}: {error}')
            continue
        row = run[1]
        if any(value and row[key] != value for value, key in
               ((args.platform, 'platforma'), (args.framework, 'framework'), (args.model, 'model'))):
            continue
        runs.append(run)
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / 'suhrn.csv', [r[1] for r in runs])
    write_csv(args.out / 'opakovania.csv', aggregate(runs))
    audit = [{'beh': s['beh'], **r} for _, s, rows, _ in runs for r in rows]
    write_csv(args.out / 'audit_odpovedi.csv', audit)
    categories = []
    for _, summary, rows, _ in runs:
        for category in sorted({r.get('category') or 'unknown' for r in rows}):
            subset = [r for r in rows if (r.get('category') or 'unknown') == category]
            categories.append({'beh': summary['beh'], 'kategoria': category, 'pokusy': len(subset),
                               'presnost_striktna': sum(r['correct_strict'] for r in subset) / len(subset),
                               'presnost_normalizovana': sum(r['correct_normalised'] for r in subset) / len(subset)})
    write_csv(args.out / 'kategorie.csv', categories)
    if args.legacy:
        write_csv(args.out / 'historicke_piloty.csv', legacy_summary(args.legacy))
    lines = ['# Analýza benchmarkov', '',
             'FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. '
             'BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. '
             'Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. '
             'Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.', '',
             'Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. '
             'Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. '
             'Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.', '',
             'Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. '
             'Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; '
             'powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. '
             'Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.', '',
             'Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. '
             'Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; '
             'Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani '
             'phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov '
             'servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. '
             'Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj '
             'pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, '
             'jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. '
             'Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. '
             'Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, '
             'len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, '
             'energiu preto porovnávať v rámci platformy.', '',
             'Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; '
             'počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.', '',
             '| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |',
             '|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for _, s, _, _ in runs:
        fields = ('beh', 'dataset', 'metrika', 'stav', 'pokusy', 'spravne_striktne', 'spravne_normalizovane',
                  'cas_na_spravnu_striktne_s', 'cas_na_spravnu_normalizovane_s', 'generovanie_tok_s',
                  'pamat_modelu_mb', 'ram_hosta_mb', 'energia_na_spravnu_striktne_J',
                  'energia_nad_idle_na_spravnu_striktne_J')
        lines.append('| ' + ' | '.join(display(s[k]) for k in fields) + ' |')
    lines += ['', 'Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. '
              'Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. '
              'Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.', '']
    for _, s, _, _ in runs:
        if s['upozornenia']:
            lines.append(f"- {s['beh']}: {s['upozornenia']}")
    lines += [f'- Nečitateľný beh: {f}' for f in failures]
    (args.out / 'suhrn.md').write_text('\n'.join(lines) + '\n')
    print(f'Analyzovaných behov: {len(runs)}; nečitateľných: {len(failures)}. Výstupy: {args.out}')
    for _, summary, _, _ in runs:
        print(f"  {summary['framework']} {summary['stav']}: striktne {summary['spravne_striktne']}/{summary['pokusy']}, "
              f"normalizované {summary['spravne_normalizovane']}/{summary['pokusy']}")


if __name__ == '__main__':
    main()
