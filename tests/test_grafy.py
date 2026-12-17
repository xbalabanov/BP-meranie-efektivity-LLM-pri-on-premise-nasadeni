import csv
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('grafy', ROOT / 'skripty' / 'grafy.py')
grafy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(grafy)


def write(path, rows):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def series(directory, dataset, slug, framework, correct, questions, energy='100'):
    directory.mkdir(parents=True)
    beh = f'2026-12-11_000000_m5_{framework}_{slug}_Q4_K_M_{"sql" if dataset == "booksql" else "cot"}_r1'
    write(directory / 'suhrn.csv', [{
        'beh': beh, 'platforma': 'm5', 'dataset': dataset, 'framework': framework, 'model': 'id-' + framework,
        'kvantizacia': 'Q4_K_M', 'stav': 'completed', 'pokusy': len(questions), 'planovane': len(questions),
        'spravne_striktne': correct, 'presnost_striktna': correct / len(questions), 'generovanie_tok_s': '30',
        'ttft_median_s': '0.5', 'cas_na_spravnu_striktne_s': '10', 'energia_na_otazku_J': energy,
        'energia_na_spravnu_striktne_J': '120', 'max_gpu_mem_mb_nad_idle': '6000',
        'pamat_modelu_mb': '6144', 'zdroj_vykonu': 'powermetrics (CPU+GPU+ANE)'}])
    write(directory / 'audit_odpovedi.csv', [{'beh': beh, 'question_id': q} for q in questions])


class ComparisonTests(unittest.TestCase):
    def test_model_slug_from_run_id_and_wilson_interval(self):
        row = {'beh': '2026-12-11_004202_m5_llama.cpp_qwen3.5-9b_Q4_K_M_cot_r1',
               'framework': 'llama.cpp', 'model': 'unsloth/Qwen3.5-9B-GGUF:Q4_K_M'}
        self.assertEqual(grafy.model_slug(row), 'qwen3.5-9b')
        low, high = grafy.wilson(150, 200)
        self.assertAlmostEqual(low, 0.6855, places=3)
        self.assertAlmostEqual(high, 0.8048, places=3)

    def test_series_are_merged_per_dataset_model_framework(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            series(tmp / 'a', 'finqa', 'gemma4-e4b', 'llama.cpp', 3, ['q1', 'q2', 'q3', 'q4'])
            series(tmp / 'b', 'finqa', 'qwen3.5-9b', 'ollama', 2, ['q1', 'q2', 'q3', 'q4'])
            series(tmp / 'c', 'booksql', 'gemma4-e4b', 'llama.cpp', 1, ['s1', 's2'])
            groups, platform = grafy.load_comparison([tmp / 'a', tmp / 'b', tmp / 'c'])
            table = grafy.comparison_table(groups)
        self.assertEqual(platform, 'm5')
        self.assertEqual([(e['dataset'], e['model'], e['framework']) for e in table],
                         [('finqa', 'gemma4-e4b', 'llama.cpp'), ('finqa', 'qwen3.5-9b', 'ollama'),
                          ('booksql', 'gemma4-e4b', 'llama.cpp')])
        self.assertEqual(table[0]['presnost_striktna'], 0.75)

    def test_different_questions_in_one_dataset_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            series(tmp / 'a', 'finqa', 'gemma4-e4b', 'llama.cpp', 1, ['q1', 'q2'])
            series(tmp / 'b', 'finqa', 'qwen3.5-9b', 'llama.cpp', 1, ['q1', 'q3'])
            with self.assertRaisesRegex(ValueError, 'párové'):
                grafy.load_comparison([tmp / 'a', tmp / 'b'])

    def test_render_comparison_writes_figures_and_tables(self):
        try:
            os.environ.setdefault('MPLCONFIGDIR', tempfile.mkdtemp())
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
        except ImportError:
            self.skipTest('Matplotlib nie je nainštalovaný')
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            series(tmp / 'a', 'finqa', 'gemma4-e4b', 'llama.cpp', 3, ['q1', 'q2', 'q3', 'q4'])
            series(tmp / 'b', 'finqa', 'qwen3.5-9b', 'mlx-lm', 2, ['q1', 'q2', 'q3', 'q4'], energy='')
            grafy.render_comparison(plt, [tmp / 'a', tmp / 'b'], tmp / 'out')
            names = {p.name for p in (tmp / 'out').iterdir()}
        self.assertIn('01_presnost.png', names)
        self.assertIn('06_pamat_modelu.png', names)
        self.assertIn('07_presnost_vs_energia.pdf', names)
        self.assertIn('porovnanie.md', names)


if __name__ == '__main__':
    unittest.main()
