#!/usr/bin/env python3
"""Porovná odpovede dvoch behov na rovnakých otázkach (z audit_odpovedi.csv od analyza.py).

Použitie:
  python3 skripty/zhoda_odpovedi.py <analyza_A> <analyza_B> [--a FRAMEWORK] [--b FRAMEWORK] [--opakovanie 1]
  python3 skripty/zhoda_odpovedi.py --matica <analyza>   # všetky dvojice behov jednej série

Vypíše počet zhodných odpovedí, správnosť oboch behov a výsledok McNemarovho testu.
"""

import argparse
import csv
from math import comb
from pathlib import Path


def framework_of(run):
    """Vyberie framework z názvu behu (dátum_čas_platforma_framework_...)."""

    parts = run.split("_")

    if len(parts) > 3:
        return parts[3]

    return run


def repetition_of(run):
    """Posledná časť názvu behu, napríklad r1."""

    return run.split("_")[-1]


def load_all(directory):
    """Načíta odpovede všetkých behov ako runs[názov behu][ID otázky] = riadok."""

    runs = {}
    path = directory / "audit_odpovedi.csv"

    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["beh"] not in runs:
                runs[row["beh"]] = {}
            runs[row["beh"]][row["question_id"]] = row

    return runs


def load(directory, framework=None, repetition=None):
    """Načíta jeden beh. Ak ich je v priečinku viac, vyberie ho podľa frameworku a opakovania."""

    all_runs = load_all(directory)
    names = []
    for name in sorted(all_runs):
        if framework and framework_of(name) != framework:
            continue
        if repetition and repetition_of(name) != f"r{repetition}":
            continue
        names.append(name)

    if len(names) != 1:
        found = ", ".join(names) or "žiadny"
        raise ValueError(
            f"{directory}: očakávaný jeden beh, nájdené {len(names)} – zvoľ ho cez --a, --b a --opakovanie ({found})."
        )

    return names[0], all_runs[names[0]]


def mcnemar_exact(only_a, only_b):
    """Vypočíta p-hodnotu presného obojstranného McNemarovho testu. Pouziva len otazky, na kotre iba jeden z modelov odpovedal spravne."""

    n = only_a + only_b

    if n == 0:
        return 1.0

    # Pocet moznosti, ako moze vyjst rovnako velky alebo vacsi rozdiel
    combinations = 0
    for i in range(min(only_a, only_b) + 1):
        combinations += comb(n, i)

    return min(1.0, 2 * combinations / 2**n)


def is_correct(row):
    """V CSV je správnosť uložená ako text."""

    return row.get("correct_strict") == "True"


def compare(a, b):
    """Porovná dva behy otázku po otázke. Oba musia mať rovnaké otázky."""

    if set(a) != set(b):
        raise ValueError("Behy nemajú rovnaké otázky; porovnanie nie je párové.")

    result = {
        "otazky": len(a),
        "zhodne_odpovede": 0,
        "spravne_a": 0,
        "spravne_b": 0,
        "len_a_spravne": 0,
        "len_b_spravne": 0,
        "chyby_sql_a": 0,
        "chyby_sql_b": 0,
    }

    for question_id in a:
        row_a = a[question_id]
        row_b = b[question_id]

        if row_a["raw_response"].strip() == row_b["raw_response"].strip():
            result["zhodne_odpovede"] += 1
        if is_correct(row_a):
            result["spravne_a"] += 1
        if is_correct(row_b):
            result["spravne_b"] += 1
        if is_correct(row_a) and not is_correct(row_b):
            result["len_a_spravne"] += 1
        if is_correct(row_b) and not is_correct(row_a):
            result["len_b_spravne"] += 1
        if row_a.get("execution_error"):
            result["chyby_sql_a"] += 1
        if row_b.get("execution_error"):
            result["chyby_sql_b"] += 1

    result["mcnemar_p"] = mcnemar_exact(
        result["len_a_spravne"], result["len_b_spravne"]
    )

    return result


def short_label(run):
    """Krátky názov behu do tabuľky, napríklad 'ollama r1'."""

    repetition = repetition_of(run)

    if repetition.startswith("r"):
        return f"{framework_of(run)} {repetition}"

    return framework_of(run)


def run_order(run):
    """Behy sa zoradia podľa frameworku a potom podľa opakovania."""

    return framework_of(run), repetition_of(run)


def matrix(runs):
    """Porovná každý beh s každým. Vráti (názvy behov, počty zhodných odpovedí)."""

    names = sorted(runs, key=run_order)
    counts = {}

    for a in names:
        for b in names:
            counts[a, b] = compare(runs[a], runs[b])["zhodne_odpovede"]

    return names, counts


def print_matrix(runs):
    """Vypíše tabuľku zhody. Číslo stĺpca zodpovedá číslu v zátvorke na konci riadka."""

    names, counts = matrix(runs)
    width = 0
    for name in names:
        width = max(width, len(short_label(name)) + 2)

    total = len(runs[names[0]])
    print(f"Zhodné surové odpovede (z {total} otázok):")
    line = " " * width

    for i in range(len(names)):
        line += f"{i + 1:>6}"
    print(line)

    for i in range(len(names)):
        line = f"{short_label(names[i]):<{width}}"
        for other in names:
            line += f"{counts[names[i], other]:>6}"
        print(f"{line}   ({i + 1})")

    parts = []
    for name in names:
        correct = 0
        for row in runs[name].values():
            if is_correct(row):
                correct += 1
        parts.append(f"{short_label(name)} {correct}")

    print("Správne (strict): " + ", ".join(parts))


def print_comparison(name_a, name_b, result):
    """Vypíše porovnanie dvoch behov."""

    total = result["otazky"]
    print(f"A: {name_a}\nB: {name_b}")
    print(f"Otázok: {total} | zhodné odpovede: {result['zhodne_odpovede']}/{total}")
    print(
        f"Správne: A {result['spravne_a']}, B {result['spravne_b']} | "
        f"len A: {result['len_a_spravne']}, len B: {result['len_b_spravne']} | "
        f"McNemar p = {result['mcnemar_p']:.4f}"
    )

    if result["chyby_sql_a"] or result["chyby_sql_b"]:
        print(f"Chyby SQL: A {result['chyby_sql_a']}, B {result['chyby_sql_b']}")


def main():
    """Porovná dva behy, alebo pri --matica všetky behy jednej série."""

    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("a", type=Path)
    ap.add_argument("b", type=Path, nargs="?")
    ap.add_argument(
        "--matica",
        action="store_true",
        help="zhoda všetkých dvojíc behov v priečinku A",
    )
    ap.add_argument(
        "--a", dest="fw_a", help="framework behu A, ak je v priečinku viac behov"
    )
    ap.add_argument(
        "--b", dest="fw_b", help="framework behu B, ak je v priečinku viac behov"
    )
    ap.add_argument(
        "--opakovanie", type=int, help="číslo opakovania, ak ich má séria viac"
    )
    args = ap.parse_args()
    if args.b is None and not args.matica:
        ap.error("chýba druhý priečinok B (alebo použi --matica)")

    try:
        if args.matica:
            runs = load_all(args.a)
            if len(runs) < 2:
                raise ValueError(f"{args.a}: na maticu treba aspoň dva behy.")
            print_matrix(runs)
        else:
            name_a, a = load(args.a, args.fw_a, args.opakovanie)
            name_b, b = load(args.b, args.fw_b, args.opakovanie)
            print_comparison(name_a, name_b, compare(a, b))
    except (OSError, ValueError, KeyError) as error:
        ap.error(str(error))


if __name__ == "__main__":
    main()
