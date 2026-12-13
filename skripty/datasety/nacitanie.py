"""Načítanie datasetu a výber otázok (FinQA, BookSQL) pre beh.

Krok 3b – presunúť z compare_frameworks.py (stav commitu c702888):
    dataset_info          r. 1026–1030
    load_dataset          r. 1033–1037
    select_booksql        r. 1040–1047
    prepare_booksql       r. 1050–1055
(FinQA prompt – PROMPTS, format_table, build_prompt, OP_CATEGORY, question_category,
 r. 114–167 – patrí do datasety/finqa.py.)
"""
import json
import os
import random

from datasety import booksql
from meranie.pomocne import ROOT, file_sha256
