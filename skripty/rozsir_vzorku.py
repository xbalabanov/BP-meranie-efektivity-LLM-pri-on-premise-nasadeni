#!/usr/bin/env python3
"""Pevná vzorka n otázok pre porovnanie modelov, ktorá obsahuje pôvodnú vzorku.

FinQA: pôvodné ID (napr. 100 z benchmarku frameworkov) + ďalšie náhodné ID zo
zvyšku test.json (seed), kým nie je n. Prvých len(base) ID je pôvodná vzorka v
pôvodnom poradí, takže staré behy ostávajú spárované s novými.

BookSQL: prvých n informatívnych otázok po zamiešaní celého val so seedom –
presne ten istý postup ako benchmark (spusti_merania --mode benchmark), preto je
prvých 100 zhodných so vzorkou benchmarku n=100 pri rovnakom seede.

Iba štandardná knižnica. Výstup = JSON zoznam ID pre --sample.
"""
import argparse
import json
from pathlib import Path
import random
import sys

import compare_frameworks as runner

ROOT = Path(runner.ROOT)


def finqa_sample(data, base, n, seed):
    ids = [item['id'] for item in data]
    if len(set(base)) != len(base) or set(base) - set(ids):
        raise ValueError('Pôvodná vzorka obsahuje duplicitné alebo neznáme ID.')
    if n < len(base) or n > len(ids):
        raise ValueError(f'n musí byť medzi {len(base)} a {len(ids)}.')
    rest = [q for q in ids if q not in set(base)]
    return list(base) + random.Random(seed).sample(rest, n - len(base))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dataset', choices=['finqa', 'booksql'], required=True)
    ap.add_argument('--n', type=int, default=200)
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--base', type=Path, help='FinQA: pôvodná vzorka (JSON zoznam ID)')
    ap.add_argument('--data', type=Path)
    ap.add_argument('--database', type=Path, default=ROOT / 'data/booksql/raw/BookSQL/accounting.sqlite')
    ap.add_argument('--sql-now', help='BookSQL: pevný referenčný dátum YYYY-MM-DD')
    ap.add_argument('--sql-timeout', type=float, default=5.0)
    ap.add_argument('--sql-max-rows', type=int, default=10000)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args(argv)
    args.data = args.data or ROOT / ('data/booksql/raw/BookSQL/val.json' if args.dataset == 'booksql'
                                     else 'data/finqa/test.json')
    if args.out.exists():
        ap.error(f'{args.out} už existuje; vzorka sa neprepisuje.')
    data = runner.load_dataset(args)
    if args.dataset == 'finqa':
        if not args.base:
            ap.error('FinQA potrebuje --base (pôvodnú vzorku).')
        base = json.loads(args.base.read_text())
        ids = finqa_sample(data, base, args.n, args.seed)
        note = f'pôvodných {len(base)} + {len(ids) - len(base)} nových (seed {args.seed})'
    else:
        if not args.sql_now:
            ap.error('BookSQL potrebuje --sql-now.')
        items, skipped = runner.select_booksql(args, data, args.seed)
        ids = [item['id'] for item in items]
        if len(ids) < args.n:
            raise SystemExit(f'Našlo sa len {len(ids)} informatívnych otázok.')
        note = f'prvých {args.n} informatívnych po zamiešaní (seed {args.seed}); vynechané: {skipped}'
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(ids, indent=2) + '\n')
    print(f'{args.out}: {len(ids)} otázok – {note}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
