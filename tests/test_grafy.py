"""Testy skriptu grafy.py na malých vymyslených dátach."""

import csv
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skripty"))

import grafy


def write(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def make_series(
    directory,
    platform,
    dataset,
    model,
    framework,
    repetitions=2,
    questions=("q1", "q2"),
    energy="100",
):
    """Vytvorí priečinok, aký po sebe necháva analyza.py."""

    directory.mkdir()
    summary = []
    answers = []

    for repetition in range(1, repetitions + 1):
        run = (
            f"2026-12-11_000000_{platform}_{framework}_{model}_Q4_K_M_cot_r{repetition}"
        )
        summary.append(
            {
                "beh": run,
                "platforma": platform,
                "dataset": dataset,
                "framework": framework,
                "kvantizacia": "Q4_K_M",
                "stav": "completed",
                "pokusy": len(questions),
                "planovane": len(questions),
                "presnost_striktna": "0.5",
                "generovanie_tok_s": 10 * repetition,
                "cas_na_otazku_s": "2",
                "cas_na_spravnu_striktne_s": "4",
                "energia_na_otazku_J": energy,
                "energia_na_spravnu_striktne_J": energy,
                "pamat_modelu_mb": "6144",
            }
        )
        for question in questions:
            answers.append({"beh": run, "question_id": question})

    write(directory / "suhrn.csv", summary)
    write(directory / "audit_odpovedi.csv", answers)

    return directory


class ChartTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)

    def test_repetitions_are_averaged(self):
        directory = make_series(
            self.tmp / "a", grafy.PC, "finqa", "gemma4-e4b", "llama.cpp"
        )
        results = grafy.average_runs(grafy.load_runs([directory]))
        result = results[(grafy.PC, "finqa", "gemma4-e4b", "llama.cpp")]
        self.assertEqual(result["opakovania"], 2)
        self.assertEqual(result["generovanie_tok_s"], 15)

    def test_missing_value_is_not_averaged(self):
        directory = make_series(
            self.tmp / "a", grafy.PC, "finqa", "gemma4-e4b", "llama.cpp", energy=""
        )
        results = grafy.average_runs(grafy.load_runs([directory]))
        result = results[(grafy.PC, "finqa", "gemma4-e4b", "llama.cpp")]
        self.assertIsNone(result["energia_na_otazku_J"])

    def test_different_questions_are_rejected(self):
        first = make_series(
            self.tmp / "a", grafy.PC, "finqa", "gemma4-e4b", "llama.cpp"
        )
        second = make_series(
            self.tmp / "b",
            grafy.PC,
            "finqa",
            "qwen3.5-9b",
            "llama.cpp",
            questions=("q1", "q3"),
        )
        with self.assertRaisesRegex(ValueError, "iné otázky"):
            grafy.load_runs([first, second])

    def test_same_series_twice_is_rejected(self):
        directory = make_series(
            self.tmp / "a", grafy.PC, "finqa", "gemma4-e4b", "llama.cpp"
        )
        with self.assertRaisesRegex(ValueError, "viackrát"):
            grafy.load_runs([directory, directory])

    def test_confidence_interval_and_number_format(self):
        low, high = grafy.confidence_interval(0.75, 200)
        self.assertAlmostEqual(low, 0.6855, places=3)
        self.assertAlmostEqual(high, 0.8048, places=3)
        self.assertEqual(grafy.format_number(3306.4, 0), "3\u00a0306")
        self.assertEqual(grafy.format_number(77.5, 1), "77,5")

    @unittest.skipUnless(
        importlib.util.find_spec("matplotlib"), "Matplotlib nie je nainštalovaný"
    )
    def test_charts_without_data_are_skipped(self):
        os.environ.setdefault("MPLCONFIGDIR", str(self.tmp / "matplotlib"))
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        pc = make_series(self.tmp / "pc", grafy.PC, "finqa", "gemma4-e4b", "llama.cpp")
        out = self.tmp / "grafy"

        # Iba PC: grafy s Macom sa vynechajú
        grafy.save_charts(plt, grafy.average_runs(grafy.load_runs([pc])), out)
        self.assertTrue((out / "01_presnost.pdf").exists())
        self.assertTrue((out / "hodnoty.csv").exists())
        self.assertFalse((out / "05_mac_a_pc.pdf").exists())

        # PC aj Mac: nakreslia sa všetky
        mac = make_series(
            self.tmp / "mac", grafy.MAC, "finqa", "gemma4-e4b", "llama.cpp", energy=""
        )
        grafy.save_charts(plt, grafy.average_runs(grafy.load_runs([pc, mac])), out)
        self.assertEqual(len(list(out.glob("*.pdf"))), 6)


if __name__ == "__main__":
    unittest.main()
