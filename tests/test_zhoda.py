import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('zhoda', ROOT / 'skripty' / 'zhoda_odpovedi.py')
zhoda = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zhoda)


def row(raw, correct, error=''):
    return {'raw_response': raw, 'correct_strict': str(correct), 'execution_error': error}


class AgreementTests(unittest.TestCase):
    def test_mcnemar_exact_two_sided(self):
        self.assertEqual(zhoda.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(zhoda.mcnemar_exact(0, 5), 0.0625)
        self.assertAlmostEqual(zhoda.mcnemar_exact(9, 11), 0.8238, places=4)

    def test_compare_counts_identical_answers_and_discordant_pairs(self):
        a = {'q1': row('SELECT 1', True), 'q2': row('x', False), 'q3': row('y ', True)}
        b = {'q1': row('SELECT 1', True), 'q2': row('z', True), 'q3': row('y', False, 'no such column')}
        result = zhoda.compare(a, b)
        self.assertEqual(result['zhodne_odpovede'], 2)
        self.assertEqual((result['len_a_spravne'], result['len_b_spravne']), (1, 1))
        self.assertEqual(result['chyby_sql_b'], 1)

    def test_different_question_sets_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'párové'):
            zhoda.compare({'q1': row('a', True)}, {'q2': row('a', True)})

    def test_matrix_counts_all_pairs_and_labels_repetitions(self):
        runs = {'2026-12-12_1_pc_llama.cpp_m_q_cot_r1': {'q1': row('a', True), 'q2': row('b', False)},
                '2026-12-12_1_pc_llama.cpp_m_q_cot_r2': {'q1': row('a', True), 'q2': row('c', True)},
                '2026-12-12_1_pc_ollama_m_q_cot_r1': {'q1': row('x', False), 'q2': row('c', True)}}
        names, counts = zhoda.matrix(runs)
        self.assertEqual([zhoda.short_label(n) for n in names], ['llama.cpp r1', 'llama.cpp r2', 'ollama r1'])
        self.assertEqual(counts[names[0], names[0]], 2)
        self.assertEqual(counts[names[0], names[1]], 1)
        self.assertEqual(counts[names[1], names[2]], 1)
        self.assertEqual(counts[names[0], names[2]], 0)


if __name__ == '__main__':
    unittest.main()
