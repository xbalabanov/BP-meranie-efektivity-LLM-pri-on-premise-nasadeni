#!/usr/bin/env python3
"""Vytvorí pevnú vzorku otázok (JSON zoznam ID), ktorá sa zadáva cez --sample.

FinQA: k pôvodnej vzorke (--base) sa náhodne pridajú ďalšie otázky, kým ich nie je n.
Pôvodné otázky ostanú na začiatku, preto sa dajú porovnať aj so staršími behmi.

BookSQL: otázky sa zamiešajú podľa seedu a vezme sa prvých n, ktorých správny
výsledok nie je prázdny. Rovnako vyberá otázky aj spusti_merania.py.
"""

import argparse
import json
from pathlib import Path
import random
import sys

import compare_frameworks as runner

ROOT = Path(runner.ROOT)


def question_ids(items):
    """Vráti ID otazok v rovnakom poradi."""

    ids = []

    for item in items:
        ids.append(item["id"])

    return ids


def finqa_sample(data, base, n, seed):
    """K pôvodnej vzorke pridá náhodné otázky tak, aby ich bolo spolu n."""

    ids = question_ids(data)
    if len(set(base)) != len(base) or not set(base).issubset(ids):
        raise ValueError("Pôvodná vzorka obsahuje duplicitné alebo neznáme ID.")

    if n < len(base) or n > len(ids):
        raise ValueError(f"n musí byť medzi {len(base)} a {len(ids)}.")

    rest = []
    for question_id in ids:
        if question_id not in base:
            rest.append(question_id)

    # Rovnaky seed vzdy vyberie rovnaky set otazo
    generator = random.Random(seed)
    return base + generator.sample(rest, n - len(base))


def parse_arguments(argv):
    """Nacita nastavenia z prikazoveho riadka a skontroluje ich."""

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", choices=["finqa", "booksql"], required=True)
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--base", type=Path, help="FinQA: pôvodná vzorka (JSON zoznam ID)")
    ap.add_argument("--data", type=Path)
    ap.add_argument(
        "--database",
        type=Path,
        default=ROOT / "data/booksql/raw/BookSQL/accounting.sqlite",
    )
    ap.add_argument("--sql-now", help="BookSQL: pevný referenčný dátum YYYY-MM-DD")
    ap.add_argument("--sql-timeout", type=float, default=5.0)
    ap.add_argument("--sql-max-rows", type=int, default=10000)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    if args.out.exists():
        ap.error(f"{args.out} už existuje; vzorka sa neprepisuje.")
    if args.dataset == "finqa" and not args.base:
        ap.error("FinQA potrebuje --base (pôvodnú vzorku).")
    if args.dataset == "booksql" and not args.sql_now:
        ap.error("BookSQL potrebuje --sql-now.")
    if args.data is None:
        if args.dataset == "booksql":
            args.data = ROOT / "data/booksql/raw/BookSQL/val.json"
        else:
            args.data = ROOT / "data/finqa/test.json"

    return args


def main(argv=None):
    """Vyberie otázky a uloží ich do nového súboru."""

    args = parse_arguments(argv)
    data = runner.load_dataset(args)

    if args.dataset == "finqa":
        base = json.loads(args.base.read_text())
        ids = finqa_sample(data, base, args.n, args.seed)
        added = len(ids) - len(base)
        note = f"pôvodných {len(base)} + {added} nových (seed {args.seed})"
    else:
        items, skipped = runner.select_booksql(args, data, args.seed)
        ids = question_ids(items)
        if len(ids) < args.n:
            raise SystemExit(f"Našlo sa len {len(ids)} informatívnych otázok.")
        note = f"prvých {args.n} informatívnych po zamiešaní (seed {args.seed}); vynechané: {skipped}"

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(ids, indent=2) + "\n")
    print(f"{args.out}: {len(ids)} otázok – {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
