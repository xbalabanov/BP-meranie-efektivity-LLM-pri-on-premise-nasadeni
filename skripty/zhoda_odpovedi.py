#!/usr/bin/env python3
"""Porovná odpovede dvoch behov na rovnakých otázkach (z audit_odpovedi.csv výstupov analyza.py).

Použitie:
  python3 skripty/zhoda_odpovedi.py <analyza_A> <analyza_B> [--a FRAMEWORK] [--b FRAMEWORK]
  python3 skripty/zhoda_odpovedi.py --matica <analyza>   # všetky dvojice behov jednej série

Vypíše počet zhodných surových odpovedí, správnosť oboch a párový McNemarov test
(presný binomický) pre otázky, kde sa správnosť líši.
"""

import argparse
import csv
from math import comb
from pathlib import Path


def framework_of(run):
    parts = run.split('_')
    return parts[3] if len(parts) > 3 else run


def load_all(directory):
    runs = {}
    with (directory / 'audit_odpovedi.csv').open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            runs.setdefault(row['beh'], {})[row['question_id']] = row
    return runs


def load(directory, framework=None):
    runs = {run: rows for run, rows in load_all(directory).items()
            if not framework or framework_of(run) == framework}
    if len(runs) != 1:
        raise ValueError(f'{directory}: očakávaný jeden beh, nájdené {len(runs)} – zvoľ ho cez --a/--b '
                         f'({", ".join(sorted(runs)) or "žiadny"}).')
    return next(iter(runs.items()))


def mcnemar_exact(only_a, only_b):
    """Obojstranná p-hodnota presného McNemarovho testu."""
    n = only_a + only_b
    if not n:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def compare(a, b):
    common = [q for q in a if q in b]
    if len(common) != len(a) or len(common) != len(b):
        raise ValueError('Behy nemajú rovnaké otázky; porovnanie nie je párové.')
    correct = lambda row: row.get('correct_strict') == 'True'
    same = sum(a[q]['raw_response'].strip() == b[q]['raw_response'].strip() for q in common)
    only_a = sum(correct(a[q]) and not correct(b[q]) for q in common)
    only_b = sum(correct(b[q]) and not correct(a[q]) for q in common)
    return {'otazky': len(common), 'zhodne_odpovede': same,
            'spravne_a': sum(correct(a[q]) for q in common), 'spravne_b': sum(correct(b[q]) for q in common),
            'len_a_spravne': only_a, 'len_b_spravne': only_b, 'mcnemar_p': mcnemar_exact(only_a, only_b),
            'chyby_sql_a': sum(bool(a[q].get('execution_error')) for q in common),
            'chyby_sql_b': sum(bool(b[q].get('execution_error')) for q in common)}


def short_label(run):
    rep = run.rsplit('_', 1)[-1]
    return f'{framework_of(run)} {rep}' if rep.startswith('r') else framework_of(run)


def matrix(runs):
    """Počty zhodných surových odpovedí pre každú dvojicu behov (párovo, rovnaké otázky)."""
    names = sorted(runs, key=lambda run: (framework_of(run), run.rsplit('_', 1)[-1]))
    return names, {(a, b): compare(runs[a], runs[b])['zhodne_odpovede'] for a in names for b in names}


def print_matrix(runs):
    names, counts = matrix(runs)
    labels = [short_label(n) for n in names]
    width = max(len(label) for label in labels) + 2
    total = len(next(iter(runs.values())))
    print(f'Zhodné surové odpovede (z {total} otázok):')
    print(' ' * width + ''.join(f'{i + 1:>6}' for i in range(len(names))))
    for i, (name, label) in enumerate(zip(names, labels)):
        print(f'{label:<{width}}' + ''.join(f'{counts[name, other]:>6}' for other in names) + f'   ({i + 1})')
    print('Správne (strict): ' + ', '.join(
        f'{label} {sum(r.get("correct_strict") == "True" for r in runs[name].values())}'
        for name, label in zip(names, labels)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('a', type=Path)
    ap.add_argument('b', type=Path, nargs='?')
    ap.add_argument('--matica', action='store_true', help='zhoda všetkých dvojíc behov v priečinku A')
    ap.add_argument('--a', dest='fw_a', help='framework behu A, ak je v priečinku viac behov')
    ap.add_argument('--b', dest='fw_b', help='framework behu B, ak je v priečinku viac behov')
    args = ap.parse_args()
    if args.matica:
        try:
            runs = load_all(args.a)
            if len(runs) < 2:
                raise ValueError(f'{args.a}: na maticu treba aspoň dva behy.')
            print_matrix(runs)
        except (OSError, ValueError, KeyError) as error:
            ap.error(str(error))
        return
    if args.b is None:
        ap.error('chýba druhý priečinok B (alebo použi --matica)')
    try:
        name_a, a = load(args.a, args.fw_a)
        name_b, b = load(args.b, args.fw_b)
        r = compare(a, b)
    except (OSError, ValueError, KeyError) as error:
        ap.error(str(error))
    print(f'A: {name_a}\nB: {name_b}')
    print(f"Otázok: {r['otazky']} | zhodné odpovede: {r['zhodne_odpovede']}/{r['otazky']}")
    print(f"Správne: A {r['spravne_a']}, B {r['spravne_b']} | len A: {r['len_a_spravne']}, len B: {r['len_b_spravne']} "
          f"| McNemar p = {r['mcnemar_p']:.4f}")
    if r['chyby_sql_a'] or r['chyby_sql_b']:
        print(f"Chyby SQL: A {r['chyby_sql_a']}, B {r['chyby_sql_b']}")


if __name__ == '__main__':
    main()
