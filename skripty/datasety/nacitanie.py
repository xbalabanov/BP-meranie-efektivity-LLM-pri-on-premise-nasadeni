"""Načítanie datasetu a výber otázok (FinQA, BookSQL) pre beh."""

import json
import os
import random

from datasety import booksql
from meranie.pomocne import ROOT, file_sha256


def dataset_info(path, data, warm_item):
    return {
        "name": "finqa",
        "split": os.path.splitext(os.path.basename(path))[0],
        "file": os.path.relpath(os.path.abspath(path), ROOT),
        "sha256": file_sha256(path),
        "n": len(data),
        "question_ids": [d.get("id") for d in data],
        "warmup_question_id": warm_item.get("id") if warm_item else None,
    }


def load_dataset(args):
    if getattr(args, "dataset", "finqa") == "booksql":
        return booksql.load_data(args.data)
    with open(args.data) as stream:
        return json.load(stream)


def select_booksql(args, data, seed=None):
    """First args.n informative BookSQL questions: in file order, or after a seeded
    shuffle of the whole file (benchmark). Returns (items, skipped counts by reason)."""
    if not args.sql_now:
        raise ValueError(
            "BookSQL vyžaduje --sql-now YYYY-MM-DD pre opakovateľné relatívne dátumy."
        )
    order = random.Random(seed).sample(data, len(data)) if seed is not None else data
    return booksql.select_informative(
        args.database, order, args.n, args.sql_now, args.sql_timeout, args.sql_max_rows
    )


def prepare_booksql(args, data):
    if getattr(args, "dataset", "finqa") != "booksql":
        return None
    if not args.sql_now:
        raise ValueError(
            "BookSQL vyžaduje --sql-now YYYY-MM-DD pre opakovateľné relatívne dátumy."
        )
    return booksql.Task(
        args.database, data, args.sql_now, args.sql_timeout, args.sql_max_rows
    )
