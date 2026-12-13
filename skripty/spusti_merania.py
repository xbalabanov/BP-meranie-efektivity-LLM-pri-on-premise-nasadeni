#!/usr/bin/env python3
"""Celý pilot jedným príkazom: kontrola prostredia → réžia → frameworky → analýza.

Predvolene 10 otázok: Ollama A–B–B–A, na Macu aj A–B–B–A s energiou,
a potom vybrané frameworky (3 opakovania; na Macu všetky štyri).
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


def arguments(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--mode', choices=['full', 'quick', 'benchmark'], default='full',
                    help='full: pôvodný postup s réžiou; quick: 2 otázky; benchmark: 100 otázok bez kontroly réžie')
    ap.add_argument('--config', type=Path, default=Path(runner.default_config_path()))
    ap.add_argument('--n', type=int, help='otázok v každom behu (full=10, quick=2, benchmark=100)')
    ap.add_argument('--reps', type=int, help='opakovania frameworkov (quick=1, inak 3)')
    ap.add_argument('--max_tokens', type=int, help='limit odpovede (quick/benchmark=2048, full=1024)')
    ap.add_argument('--seed', type=int, default=42, help='seed náhodnej vzorky pre benchmark')
    ap.add_argument('--verbose', action='store_true', help='vypísať výsledok každej otázky (quick automaticky)')
    ap.add_argument('--sample', type=Path, help='pevný JSON zoznam ID namiesto prvých n otázok')
    ap.add_argument('--dataset', choices=['finqa', 'booksql'], default='finqa')
    ap.add_argument('--data', type=Path)
    ap.add_argument('--database', type=Path, default=ROOT / 'data/booksql/raw/BookSQL/accounting.sqlite')
    ap.add_argument('--sql-now', help='pevný referenčný dátum YYYY-MM-DD pre BookSQL')
    ap.add_argument('--sql-timeout', type=float, default=5.0)
    ap.add_argument('--sql-max-rows', type=int, default=10000)
    ap.add_argument('--frameworks', default=('llama.cpp,ollama,lmstudio,mlx-lm'
                                            if sys.platform == 'darwin' else 'llama.cpp,ollama'),
                    help='frameworky merania; na Macu predvolene všetky štyri')
    ap.add_argument('--len-rezia', action='store_true', help='vynechať záverečný pilot frameworkov')
    ap.add_argument('--bez-energie', action='store_true', help='na Macu vynechať powermetrics a druhý blok réžie')
    ap.add_argument('--dry-run', action='store_true', help='len vypísať plán, bez služieb, sudo a zápisu súborov')
    ap.add_argument('--outdir', type=Path, default=ROOT / 'vysledky', help='koreň pre samostatný priečinok série')
    ap.add_argument('--resume', type=Path, help='pokračovať od začiatku nedokončeného bloku uloženej série')
    args = ap.parse_args(argv)
    args.data = args.data or ROOT / ('data/booksql/raw/BookSQL/val.json' if args.dataset == 'booksql' else 'data/finqa/test.json')
    args.n = args.n if args.n is not None else {'full': 10, 'quick': 2, 'benchmark': 100}[args.mode]
    args.reps = args.reps if args.reps is not None else (1 if args.mode == 'quick' else 3)
    if args.max_tokens is None and args.mode != 'full':
        args.max_tokens = 2048
    if args.max_tokens is not None and args.max_tokens < 1:
        ap.error('max_tokens musí byť kladné')
    if args.mode != 'full' and args.len_rezia:
        ap.error('--len-rezia patrí iba k režimu full')
    if args.resume:
        options = {s.split('=')[0] for s in (sys.argv[1:] if argv is None else argv) if s.startswith('--')}
        if options - {'--resume', '--dry-run'}:
            ap.error('--resume preberá pôvodné nastavenia; možno pridať iba --dry-run')
    if args.n < 1 or args.reps < 1:
        ap.error('n a reps musia byť kladné')
    for name in ('config', 'data', 'outdir', 'sample', 'resume', 'database'):
        value = getattr(args, name)
        if value is not None:
            setattr(args, name, value.expanduser().resolve())
    args.frameworks = list(dict.fromkeys(x.strip() for x in args.frameworks.split(',') if x.strip()))
    if not args.len_rezia and not args.frameworks:
        ap.error('zoznam frameworkov je prázdny')
    return args


def build_plan(args, run_dir, config_path, mac=None):
    mac = sys.platform == 'darwin' if mac is None else mac
    power = mac and not args.bez_energie
    base = [sys.executable, str(ROOT / 'skripty/compare_frameworks.py'),
            '--config', str(config_path), '--data', str(args.data), '--n', str(args.n),
            '--outdir', str(run_dir)]
    if args.dataset == 'booksql':
        base += ['--dataset', 'booksql', '--database', str(args.database),
                 '--sql-now', str(args.sql_now), '--sql-timeout', str(args.sql_timeout),
                 '--sql-max-rows', str(args.sql_max_rows)]
    if not args.verbose and args.mode != 'quick':
        base += ['--quiet']
    if args.max_tokens is not None:
        base += ['--max_tokens', str(args.max_tokens)]
    if args.sample:
        base += ['--sample', str(args.sample)]
    steps = []
    blocks = ['zaklad'] + (['energia'] if power else []) if args.mode == 'full' else []
    for block in blocks:
        for label in ('A1', 'B1', 'B2', 'A2'):
            name = f'{block}_{label}'
            command = base + ['--only', 'ollama', '--reps', '1', '--note', name]
            if label.startswith('A'):
                command += ['--no-monitor']
            elif block == 'energia':
                command += ['--power']
            steps.append({'name': name, 'block': block, 'variant': label[0],
                          'command': command, 'expected_runs': 1, 'status': 'pending', 'runs': []})
    if not args.len_rezia:
        name = 'pilot' if args.mode == 'full' else args.mode
        note = {'full': 'pilot frameworkov', 'quick': 'rychla kontrola', 'benchmark': 'standardny benchmark'}[args.mode]
        command = base + ['--only', ','.join(args.frameworks), '--reps', str(args.reps), '--note', note]
        if power:
            command += ['--power']
        steps.append({'name': name, 'block': 'pilot', 'variant': None, 'command': command,
                      'expected_runs': len(args.frameworks) * args.reps, 'status': 'pending', 'runs': []})
    return steps


def check_config(args):
    config = json.loads(args.config.read_text())
    frameworks = {fw['name']: fw for fw in config['frameworks'] if fw.get('enabled', True)}
    # Ollama je povinná len pre bloky réžie (full) alebo keď sa meria; inak napr.
    # konfigurácia iného modelu nemusí mať Ollama vôbec.
    required = set(([] if args.len_rezia else args.frameworks) + (['ollama'] if args.mode == 'full' else []))
    missing = required - frameworks.keys()
    if missing:
        raise RuntimeError('V konfigurácii chýbajú zapnuté frameworky: ' + ', '.join(sorted(missing)))
    if 'ollama' in required and frameworks['ollama'].get('api') != 'ollama':
        raise RuntimeError('Kontrola réžie potrebuje natívny Ollama klient (api=ollama).')
    data = runner.load_dataset(args)
    if not data:
        raise RuntimeError('Dataset je prázdny.')
    if args.sample:
        ids = json.loads(args.sample.read_text())
        if not isinstance(ids, list) or not ids or any(not isinstance(q, str) for q in ids):
            raise RuntimeError('Vzorka musí byť neprázdny JSON zoznam ID.')
        available = {item['id'] for item in data}
        if len(set(ids)) != len(ids) or set(ids) - available:
            raise RuntimeError('Vzorka obsahuje duplicitné alebo neznáme ID.')
    if args.dataset == 'booksql':
        index = {r['id']: r for r in data}
        selected = ids if args.sample else booksql_selection(args, data)['ids']
        task = runner.prepare_booksql(args, [index[q] for q in selected])
        args.dataset_metadata = {'name': 'booksql', 'sha256': pomocne.file_sha256(str(args.data)),
                                 'database': task.metadata}
    return config, frameworks, required


def check_dependencies(frameworks, required, power):
    if not importlib.util.find_spec('psutil'):
        raise RuntimeError(f'Chýba psutil pre meranie pamäte. Nainštaluj: {shlex.join([sys.executable, "-m", "pip", "install", "psutil"])}')
    for name in sorted(required):
        fw = frameworks[name]
        if fw.get('model_file') and not Path(fw['model_file']).expanduser().is_file():
            raise RuntimeError(f'Chýba lokálny model pre {name}: {fw["model_file"]}')
        if fw.get('start_cmd'):
            executable = shlex.split(fw['start_cmd'])[0]
            if not shutil.which(executable) and not (ROOT / executable).is_file():
                raise RuntimeError(f'Chýba príkaz {executable} pre {name}. Nainštaluj ho alebo použi --len-rezia.')
    if power and not shutil.which('powermetrics'):
        raise RuntimeError('Chýba powermetrics. Použi --bez-energie alebo oprav inštaláciu systému.')


def booksql_selection(args, data=None):
    """Informative BookSQL questions (non-empty, not all-NULL reference), cached on args.

    Benchmark: seeded shuffle of the whole file, then the first n informative questions.
    Quick/full: first n informative questions in file order (the runner selects the same).
    """
    if getattr(args, 'booksql_selected', None) is None:
        data = data if data is not None else runner.load_dataset(args)
        if args.n > len(data):
            raise RuntimeError(f'Dataset má iba {len(data)} otázok, požadovaných {args.n}.')
        seed = args.seed if args.mode == 'benchmark' else None
        items, skipped = runner.select_booksql(args, data, seed)
        args.booksql_selected = {'filter': runner.booksql.SAMPLE_FILTER,
                                 'order': 'seeded_shuffle' if seed is not None else 'file_order',
                                 'seed': seed, 'skipped': skipped, 'ids': [i['id'] for i in items]}
    return args.booksql_selected


def benchmark_sample(args):
    if args.mode != 'benchmark' or args.sample:
        return None
    if args.dataset == 'booksql':
        return booksql_selection(args)['ids']
    data = runner.load_dataset(args)
    if args.n > len(data):
        raise RuntimeError(f'Dataset má iba {len(data)} otázok, požadovaných {args.n}.')
    return random.Random(args.seed).sample([item['id'] for item in data], args.n)


def check_ac_power():
    if sys.platform == 'darwin':
        result = subprocess.run(['pmset', '-g', 'batt'], capture_output=True, text=True, check=True)
        if 'AC Power' not in result.stdout:
            raise RuntimeError('Pripoj Mac k napájaniu pred spustením merania.')


def keep_awake():
    if sys.platform != 'darwin':
        return None
    executable = shutil.which('caffeinate')
    if not executable:
        raise RuntimeError('Chýba caffeinate pre zabránenie uspatiu počas merania.')
    return subprocess.Popen([executable, '-i', '-s', '-w', str(os.getpid())],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stop_owned_process(proc, group=True):
    if proc is None or proc.poll() is not None:
        return
    if os.name == 'posix' and group:
        os.killpg(proc.pid, signal.SIGTERM)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        if os.name == 'posix' and group:
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
        proc.wait()


def process_group_options():
    return ({'start_new_session': True} if os.name == 'posix'
            else {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP})


def ensure_ollama(fw, series):
    """Start only an absent local service; never kill a service owned by the user."""
    if servery.is_up(fw):
        return None
    host = urllib.parse.urlparse(fw['base_url']).hostname
    if host not in ('localhost', '127.0.0.1', '::1'):
        raise RuntimeError('Vzdialená Ollama neodpovedá; spusti ju na príslušnom stroji.')
    executable = shutil.which('ollama')
    if not executable:
        raise RuntimeError('Ollama nie je spustená a príkaz ollama sa nenašiel.')
    env = dict(os.environ, OLLAMA_HOST=fw['base_url'].rstrip('/'))
    with (series / 'ollama_service.log').open('w') as log:
        proc = subprocess.Popen([executable, 'serve'], env=env, cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT, **process_group_options())
    try:
        if not servery.wait_until_up(fw, 30, proc):
            raise RuntimeError('Ollama sa nespustila; pozri ollama_service.log.')
    except BaseException:
        stop_owned_process(proc)
        raise
    return proc


def validate_model(fw):
    # Check availability without loading/inference or silently downloading weights.
    base = fw['base_url'].rstrip('/')
    response = pomocne.http_json(base + '/api/show', {'model': fw['model']}, timeout=15)
    if not response or response.get('error'):
        command = shlex.join(['ollama', 'pull', fw['model']])
        raise RuntimeError(f'Model Ollama nie je dostupný. Pred meraním spusti: {command}')


def run_child(command):
    """Keep the POSIX controlling terminal for sudo; wait for orderly Ctrl+C cleanup."""
    # POSIX: inherit session AND foreground group. A new session loses /dev/tty;
    # a new process group without tcsetpgrp would stop on terminal input (SIGTTIN).
    options = {} if os.name == 'posix' else process_group_options()
    proc = subprocess.Popen(command, cwd=ROOT, **options)
    try:
        return proc.wait()
    except KeyboardInterrupt:
        print('\nPrerušujem meranie; čakám na uloženie výsledkov...', flush=True)
        # On POSIX the terminal has already delivered SIGINT to both processes.
        # Sending another SIGINT could interrupt the child's finally/flush block.
        if os.name != 'posix' and proc.poll() is None:
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        try:
            proc.wait(timeout=45)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            stop_owned_process(proc, group=os.name != 'posix')
        return 130


def command_value(command, flag, default=None):
    return command[command.index(flag) + 1] if flag in command else default


def prepare_resume(args):
    """Read only: restart entire incomplete blocks, preserve completed blocks and history."""
    series = args.resume
    original = json.loads((series / 'seria.json').read_text())
    manifest = copy.deepcopy(original)
    steps = manifest['steps']
    if not steps or not (series / 'behy').is_dir():
        raise RuntimeError('Séria nemá platný plán alebo priečinok behov.')
    first = steps[0]['command']
    pilot = next((s for s in steps if s['block'] == 'pilot'), None)
    args.config = series / 'config.json'
    args.data = Path(command_value(first, '--data'))
    args.dataset = command_value(first, '--dataset', 'finqa')
    args.database = Path(command_value(first, '--database', str(args.database)))
    args.sql_now = command_value(first, '--sql-now')
    args.sql_timeout = float(command_value(first, '--sql-timeout', '5.0'))
    args.sql_max_rows = int(command_value(first, '--sql-max-rows', '10000'))
    args.n = int(command_value(first, '--n'))
    sample = command_value(first, '--sample')
    args.sample = Path(sample) if sample else None
    args.len_rezia = pilot is None
    args.frameworks = command_value(pilot['command'], '--only').split(',') if pilot else []
    args.reps = int(command_value(pilot['command'], '--reps')) if pilot else 1
    args.bez_energie = not any('--power' in s['command'] for s in steps)
    args.mode = manifest.get('mode', 'full')
    incomplete = {s['block'] for s in steps if s['status'] != 'completed'}
    now = runner.iso(time.time())
    for step in steps:
        if step['block'] not in incomplete:
            for name in step['runs']:
                if not (series / 'behy' / name / 'run.json').is_file():
                    raise RuntimeError(f'Chýba uložený beh dokončeného bloku: {name}')
            continue
        if step['status'] != 'pending' or step.get('runs'):
            step.setdefault('previous_attempts', []).append(
                {k: copy.deepcopy(v) for k, v in step.items() if k != 'previous_attempts'})
        for field in ('started_at', 'finished_at', 'returncode', 'problems'):
            step.pop(field, None)
        step.update(status='pending', runs=[])
        step['command'][0] = sys.executable
    manifest.setdefault('resumes', []).append({'at': now, 'previous_status': original['status'],
                                               'restarted_blocks': sorted(incomplete)})
    manifest.update(status='preparing', analysis_status='pending')
    manifest.pop('error', None)
    manifest.pop('finished_at', None)
    return original, manifest


def save_manifest(path, manifest):
    runner.write_json_atomic(str(path), manifest)


def execute_plan(steps, run_dir, manifest, manifest_path, execute=None):
    execute = execute or run_child
    for i, step in enumerate(steps, 1):
        if step['status'] == 'completed':
            continue
        print(f'\n[{i}/{len(steps)}] {step["name"]}', flush=True)
        before = set(run_dir.glob('*/run.json'))
        step.update(status='running', started_at=runner.iso(time.time()))
        save_manifest(manifest_path, manifest)
        code = execute(step['command'])
        new = sorted(set(run_dir.glob('*/run.json')) - before)
        step['runs'] = [str(p.parent.relative_to(run_dir)) for p in new]
        problems = []
        if len(new) != step['expected_runs']:
            problems.append(f'Očakávaných behov {step["expected_runs"]}, uložených {len(new)}')
        for path in new:
            try:
                meta = json.loads(path.read_text())
                status = meta.get('status', {})
                if status.get('state') != 'completed' or status.get('error_count'):
                    problems.append(f'{path.parent.name}: {status}')
                count = sum(bool(line.strip()) for line in (path.parent / 'requests.jsonl').read_text().splitlines())
                if not count or count != meta.get('dataset', {}).get('n'):
                    problems.append(f'{path.parent.name}: neúplný počet uložených požiadaviek ({count})')
            except (OSError, ValueError) as error:
                problems.append(str(error))
        step.update(returncode=code, finished_at=runner.iso(time.time()), problems=problems)
        step['status'] = 'interrupted' if code == 130 else ('failed' if code or problems else 'completed')
        save_manifest(manifest_path, manifest)
        if step['status'] != 'completed':
            print('Ďalšie merania sa zastavujú. Už uložené dáta sa vyhodnotia.', flush=True)
            return 130 if code == 130 else 1
    return 0


def write_overhead_report(steps, run_dir, output):
    # Called only after all measurement processes have finished.
    import analyza
    import statistics
    rows, warnings = [], []
    for block in ('zaklad', 'energia'):
        selected = [s for s in steps if s['block'] == block]
        if not selected:
            continue
        if len(selected) != 4 or any(s['status'] != 'completed' for s in selected):
            warnings.append(f'{block}: neúplný blok A–B–B–A; rozdiel sa nepočíta.')
            continue
        groups = {'A': [], 'B': []}
        answers = []
        for step in selected:
            meta, summary, details, eligible = analyza.analyse_run(run_dir / step['runs'][0])
            if not eligible:
                warnings.append(f'{block}: beh {summary["beh"]} nie je platný pre porovnanie.')
                break
            groups[step['variant']].append(summary)
            answers.append([(r['question_id'], r.get('raw_response'), r.get('in_tokens'), r.get('out_tokens')) for r in details])
            if summary['upozornenia'] and step['variant'] == 'B':
                warnings.append(f'{step["name"]}: {summary["upozornenia"]}')
        if any(len(g) != 2 for g in groups.values()):
            continue
        same = all(a == answers[0] for a in answers[1:])
        if not same:
            warnings.append(f'{block}: odpovede alebo počty tokenov sa líšia; rozdiel nemožno pripísať iba monitoringu.')
        for metric in ('cas_poziadaviek_s', 'ttft_median_s', 'generovanie_tok_s'):
            a, b = ([s[metric] for s in groups[v]] for v in ('A', 'B'))
            ma = statistics.mean(a) if all(v is not None for v in a) else None
            mb = statistics.mean(b) if all(v is not None for v in b) else None
            rows.append({'blok': block, 'metrika': metric, 'A_priemer': ma, 'B_priemer': mb,
                         'rozdiel_percent': (mb / ma - 1) * 100 if ma and mb is not None else None,
                         'zhodne_odpovede_a_tokeny': same})
    analyza.write_csv(output / 'rezia.csv', rows)
    text = ['# Kontrola réžie monitoringu', '',
            'A = bez senzorov; B = monitoring (blok energia na Macu zahŕňa aj powermetrics). '
            'Rozdiel = 100 × (priemer B / priemer A − 1). Dve merania na variant sú orientačné. '
            'Pri čase a TTFT je kladný rozdiel spomalenie, pri tok/s zrýchlenie.', '',
            '| Blok | Metrika | A | B | Rozdiel % | Rovnaké odpovede a tokeny |',
            '|---|---|---:|---:|---:|---|']
    for row in rows:
        text.append('| ' + ' | '.join(analyza.display(v) for v in row.values()) + ' |')
    text += [''] + ['- ' + warning for warning in warnings]
    (output / 'rezia.md').write_text('\n'.join(text) + '\n')


def main(argv=None):
    args = arguments(argv)
    original = None
    try:
        if args.resume:
            original, manifest = prepare_resume(args)
        config, frameworks, required = check_config(args)
        if original and original.get('dataset') != getattr(args, 'dataset_metadata', None):
            raise RuntimeError('Dataset alebo databáza sa od pôvodnej série zmenili; vytvor novú sériu.')
        sample_ids = benchmark_sample(args) if not args.resume else None
    except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError, runner.booksql.sqlite3.Error) as error:
        print(f'Chyba vstupov: {error}', file=sys.stderr)
        return 1
    ident = (manifest['series_id'] if args.resume else
             datetime.datetime.now().strftime('seria_%Y-%m-%d_%H%M%S_') + uuid.uuid4().hex[:6])
    series = args.resume or args.outdir / ident
    run_dir = series / 'behy'
    if sample_ids is not None:
        args.sample = series / 'sample.json'
    output = Path(manifest['analysis_dir']) if args.resume else ROOT / 'analyza_out' / ident
    steps = manifest['steps'] if args.resume else build_plan(args, run_dir, series / 'config.json')
    remaining = [s for s in steps if s['status'] != 'completed']
    if not remaining:
        print('Séria je už dokončená; nie je čo opakovať.')
        return 0
    print(f'Plán: {sum(s["expected_runs"] for s in remaining)} behov, '
          f'{"pevná vzorka" if args.sample else str(args.n) + " otázok na beh"}.', flush=True)
    selection = getattr(args, 'booksql_selected', None)
    if selection:
        print(f'BookSQL vzorka: {selection["order"]}, vynechané neinformatívne referencie: '
              f'{selection["skipped"] or "žiadne"}', flush=True)
    for step in steps:
        if step['status'] == 'completed':
            print(f'  {step["name"]}: hotové, preskakujem', flush=True)
            continue
        detail = shlex.join(step['command']) if args.dry_run else f'{step["expected_runs"]} behov'
        print(f'  {step["name"]}: {detail}', flush=True)
    analysis_command = [sys.executable, str(ROOT / 'skripty/analyza.py'), '--input', str(run_dir), '--out', str(output)]
    if args.dry_run:
        print('  analýza: ' + shlex.join(analysis_command), flush=True)
    if args.dry_run:
        return 0
    power = any('--power' in s['command'] for s in remaining)
    try:
        check_dependencies(frameworks, required, power)
        if args.mode != 'full':
            check_ac_power()
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        print(f'Kontrola prostredia zlyhala: {error}', file=sys.stderr)
        return 1
    if args.resume:
        backup = series / ('seria_pred_pokracovanim_' + uuid.uuid4().hex[:8] + '.json')
        backup.write_text(json.dumps(original, indent=2, ensure_ascii=False) + '\n')
    else:
        run_dir.mkdir(parents=True)
        (series / 'config.json').write_text(json.dumps(config, indent=2, ensure_ascii=False) + '\n')
        if sample_ids is not None:
            args.sample.write_text(json.dumps(sample_ids, indent=2) + '\n')
        manifest = {'series_id': ident, 'started_at': runner.iso(time.time()), 'status': 'preparing',
                    'mode': args.mode, 'sample_seed': args.seed if sample_ids is not None else None,
                    'steps': steps, 'analysis_dir': str(output), 'analysis_status': 'pending'}
        if args.dataset == 'booksql':
            manifest['dataset'] = args.dataset_metadata
            selection = getattr(args, 'booksql_selected', None)
            if selection:
                manifest['sample_selection'] = {k: v for k, v in selection.items() if k != 'ids'}
    manifest_path = series / 'seria.json'
    save_manifest(manifest_path, manifest)
    owned_ollama, awake, code = None, None, 1
    try:
        awake = keep_awake()
        if 'ollama' in required:
            owned_ollama = ensure_ollama(frameworks['ollama'], series)
            validate_model(frameworks['ollama'])
        if power and os.geteuid() != 0:
            print('Na meranie energie autorizuj sudo. Celý skript spúšťaj ako bežný používateľ.', flush=True)
            if subprocess.call(['sudo', '-v']):
                raise RuntimeError('Sudo nebolo autorizované. Môžeš použiť --bez-energie.')
        manifest['status'] = 'running'
        code = execute_plan(steps, run_dir, manifest, manifest_path)
    except KeyboardInterrupt:
        code = 130
    except (OSError, RuntimeError, ValueError) as error:
        manifest['error'] = str(error)
        print(f'Chyba: {error}', file=sys.stderr)
    finally:
        stop_owned_process(owned_ollama)
        stop_owned_process(awake, group=False)
        manifest['status'] = 'interrupted' if code == 130 else ('failed' if code else 'completed')
        manifest['finished_at'] = runner.iso(time.time())
        save_manifest(manifest_path, manifest)
    if list(run_dir.glob('*/run.json')):
        try:
            analysis_code = run_child(analysis_command)
            manifest['analysis_status'] = 'completed' if analysis_code == 0 else 'failed'
            if analysis_code == 0:
                if any(s['block'] in ('zaklad', 'energia') for s in steps):
                    write_overhead_report(steps, run_dir, output)
            else:
                code = code or analysis_code
        except (OSError, ValueError, RuntimeError) as error:
            manifest['analysis_status'], manifest['analysis_error'] = 'failed', str(error)
            code = code or 1
        save_manifest(manifest_path, manifest)
    print(f'\nSéria: {series}\nStav meraní: {manifest["status"]}\nAnalýza: {manifest["analysis_status"]}', flush=True)
    if manifest['analysis_status'] == 'completed':
        print(f'Súhrn: {output / "suhrn.md"}', flush=True)
        if any(s['block'] in ('zaklad', 'energia') for s in steps):
            print(f'Réžia: {output / "rezia.md"}', flush=True)
    return code


if __name__ == '__main__':
    sys.exit(main())
