"""Načítanie datasetu a výber otázok (FinQA, BookSQL) pre beh."""

import json
import os
import random

from datasety import booksql
from meranie.pomocne import ROOT, file_sha256


def dataset_info(path, data, warm_item):
    """Udaje o datasete, ktore sa ulozia do run.json"""

    file_name = os.path.basename(path)
    split = os.path.splitext(file_name)[0]

    # Podla ID vieme neskor overit, ze behy mali rovnake otazky
    question_ids = []
    for item in data:
        question_ids.append(item.get("id"))

    # Otazka na zahriatie nepatri do meranej vzorky a nemusi existovat
    warmup_question_id = None
    if warm_item is not None:
        warmup_question_id = warm_item.get("id")

    return {
        "name": "finqa",
        "split": split,
        "file": os.path.relpath(os.path.abspath(path), ROOT),
        "sha256": file_sha256(path),
        "n": len(data),
        "question_ids": question_ids,
        "warmup_question_id": warmup_question_id,
    }


def load_dataset(args):
    """Načíta všetky otázky zo súboru args.data."""

    # Ak args nema polozku dataset, pouzije sa "finqa"
    if getattr(args, "dataset", "finqa") == "booksql":
        return booksql.load_data(args.data)
    with open(args.data) as stream:
        return json.load(stream)


def select_booksql(args, data, seed=None):
    """Vyberie prvych args.n otazok z datasetu BookSQL, ktorych spravny vysledok neni prazdný. Vrati dvojicu (vybrane otazky, pocty preskocenych podla dovodu)"""

    if not args.sql_now:
        raise ValueError(
            "BookSQL vyžaduje --sql-now YYYY-MM-DD pre opakovateľné relatívne dátumy."
        )

    order = data
    if seed is not None:
        generator = random.Random(seed)
        order = generator.sample(data, len(data))

    return booksql.select_informative(
        args.database, order, args.n, args.sql_now, args.sql_timeout, args.sql_max_rows
    )


def prepare_booksql(args, data):
    """Pripravi databazu a spravne vysledky BookSQL"""

    if getattr(args, "dataset", "finqa") != "booksql":
        return None
    if not args.sql_now:
        raise ValueError(
            "BookSQL vyžaduje --sql-now YYYY-MM-DD pre opakovateľné relatívne dátumy."
        )
    return booksql.Task(
        args.database, data, args.sql_now, args.sql_timeout, args.sql_max_rows
    )
