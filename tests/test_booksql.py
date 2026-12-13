import contextlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skripty'))
from datasety import booksql
import compare_frameworks as runner
import spusti_merania as launch
import analyza


class BookSQLTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.dbpath = self.root / 'accounting.sqlite'
        with contextlib.closing(sqlite3.connect(self.dbpath)) as con:
            con.executescript('CREATE TABLE txn (name TEXT, amount REAL); '
                              "INSERT INTO txn VALUES ('A',10),('A',10),('B',20),(NULL,NULL);")
            con.commit()
        self.datafile = self.root / 'val.json'
        self.datafile.write_text(json.dumps([
            {'question': 'Total amount?', 'query': 'SELECT sum(amount) FROM txn', 'db_id': 'accounting'},
            {'question': 'List names.', 'query': 'SELECT name FROM txn ORDER BY name', 'db_id': 'accounting'},
            {'question': 'Count?', 'query': 'SELECT count(*) FROM txn', 'db_id': 'accounting'}]))
        self.data = booksql.load_data(self.datafile)
        self.db = booksql.Database(self.dbpath, '2024-02-29')

    def test_published_fields_and_stable_ids(self):
        self.assertEqual(self.data[0]['id'], 'booksql:val:0')
        self.assertEqual(self.data, booksql.load_data(self.datafile))
        for bad in ([{'question': 'Test without gold'}],
                    [dict(self.data[0]), dict(self.data[0])]):
            self.datafile.write_text(json.dumps(bad))
            with self.assertRaises(ValueError): booksql.load_data(self.datafile)

    def test_huggingface_fields_normalized_without_changing_source(self):
        original = [{'Query': 'Total amount?', 'SQL': 'SELECT sum(amount) FROM txn',
                     'Levels': 'hard', 'split': 'dev'}]
        self.datafile.write_text(json.dumps(original))
        before = self.datafile.read_bytes()
        rows = booksql.load_data(self.datafile)
        self.assertEqual(rows[0]['id'], 'booksql:val:0')
        self.assertEqual(rows[0]['question'], original[0]['Query'])
        self.assertEqual(rows[0]['query'], original[0]['SQL'])
        self.assertEqual(rows[0]['difficulty'], 'hard')
        task = booksql.Task(self.dbpath, rows, '2023-04-26')
        self.assertEqual(task.gold[rows[0]['id']], [(40.0,)])
        self.assertIn('Total amount?', task.prompt(rows[0]))
        self.assertEqual(self.datafile.read_bytes(), before)
        self.datafile.write_text(json.dumps([{'id': 0, 'Query': 'Total?', 'Level': 'hard'}]))
        with self.assertRaisesRegex(ValueError, 'referenčné query'):
            booksql.load_data(self.datafile)

    def test_prompt_has_schema_and_no_gold(self):
        task = booksql.Task(self.dbpath, self.data, '2024-02-29')
        prompt = task.prompt(self.data[0])
        self.assertIn('CREATE TABLE txn', prompt)
        self.assertIn('2024-02-29', prompt)
        self.assertNotIn('SELECT sum(amount)', prompt)

    def test_clock_is_frozen_in_all_supported_forms(self):
        rows = self.db.execute("SELECT current_date, date('now'), datetime('now'), "
                               "strftime('%Y', 'now'), current_timestamp, current_time")
        self.assertEqual(rows[0], ('2024-02-29', '2024-02-29', '2024-02-29 00:00:00',
                                   '2024', '2024-02-29 00:00:00', '00:00:00'))
        self.assertEqual(self.db.execute("SELECT date(current_date, '-1 day')"), [('2024-02-28',)])

    def test_writes_attachments_extensions_and_multiple_statements_fail(self):
        before = booksql.sha256(self.dbpath)
        for sql in ["DELETE FROM txn", "ATTACH DATABASE ':memory:' AS other", 'PRAGMA writable_schema=ON',
                    'SELECT 1; DROP TABLE txn', "SELECT load_extension('missing')", 'SELECT random()',
                    'WITH t AS (SELECT 1) DELETE FROM txn']:
            with self.subTest(sql=sql), self.assertRaises((ValueError, sqlite3.Error)):
                self.db.execute(sql)
        self.assertEqual(before, booksql.sha256(self.dbpath))
        self.assertEqual(self.db.execute('SELECT count(*) FROM txn'), [(4,)])

    def test_row_memory_and_time_limits_never_score_truncated_results(self):
        limited = booksql.Database(self.dbpath, '2024-02-29', timeout=.01, max_rows=2)
        for sql in ['SELECT * FROM txn', 'SELECT zeroblob(2000000)',
                    'WITH RECURSIVE t(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM t) SELECT sum(x) FROM t']:
            with self.subTest(sql=sql), self.assertRaises((ValueError, sqlite3.Error)):
                limited.execute(sql)

    def test_comparison_preserves_duplicates_columns_nulls_and_case(self):
        self.assertTrue(booksql.result_match([(1,), (2,)], [(2,), (1,)]))
        self.assertFalse(booksql.result_match([(1,), (2,)], [(2,), (1,)], ordered=True))
        self.assertFalse(booksql.result_match([(1,)], [(1,), (1,)]))
        self.assertFalse(booksql.result_match([(1, 2)], [(2, 1)]))
        self.assertFalse(booksql.result_match([('A',)], [('a',)]))
        self.assertTrue(booksql.result_match([(None, 1)], [(None, 1.0)]))
        self.assertFalse(booksql.requires_order("SELECT 'ORDER BY' -- ORDER BY x"))
        self.assertTrue(booksql.requires_order('SELECT name FROM txn ORDER BY name'))

    def test_different_sql_same_result_and_invalid_sql(self):
        task = booksql.Task(self.dbpath, self.data, '2024-02-29')
        def score(raw):
            return task.score({'raw_response': raw, 'gold_answer': self.data[0]['query'],
                               'question_id': self.data[0]['id']})
        self.assertTrue(score('SELECT total(amount) FROM txn')['correct_strict'])
        self.assertFalse(score('SELECT 41')['correct_strict'])
        self.assertEqual(score('SELECT missing FROM txn')['parse_status'], 'execution_error')
        fenced = score('```sql\nSELECT sum(amount) FROM txn\n```')
        self.assertTrue(fenced['correct_strict'])
        self.assertFalse(fenced['format_ok'])
        self.assertFalse(score('The answer is SELECT 40')['correct_strict'])

    def test_bad_reference_rejected_before_inference(self):
        with self.assertRaisesRegex(ValueError, 'Referenčný SQL'):
            booksql.Task(self.dbpath, [{'id': 'bad', 'query': 'SELECT missing'}], '2024-02-29')

    def lowercase_db(self):
        """Like the published DB: every text value lowercase, references in title case."""
        path = self.root / 'lower.sqlite'
        with contextlib.closing(sqlite3.connect(path)) as con:
            con.executescript("CREATE TABLE txn (customer TEXT, kind TEXT, amount REAL); "
                              "INSERT INTO txn VALUES ('aaron allen','invoice',10),"
                              "('aaron allen','bill',5),('brett page','invoice',7);")
            con.commit()
        data = self.root / 'lower.json'
        data.write_text(json.dumps([
            {'Query': 'Empty?', 'SQL': "SELECT amount FROM txn WHERE kind = 'payment'"},
            {'Query': 'Null?', 'SQL': "SELECT sum(amount) FROM txn WHERE kind = 'payment'"},
            {'Query': 'Broken?', 'SQL': 'SELECT amount FROM txn WHERE customer = ""Brett Page""'},
            {'Query': 'Aaron invoices?', 'SQL': 'SELECT sum(amount) FROM txn WHERE customer = "Aaron Allen" AND kind = \'Invoice\''},
            {'Query': 'Brett?', 'SQL': "SELECT amount FROM txn WHERE customer = 'Brett Page'"},
            {'Query': 'Year?', 'SQL': "SELECT strftime('%Y', 'now'), count(*) FROM txn WHERE customer LIKE '%Allen%'"}]))
        return path, booksql.load_data(data)

    def test_literals_lowercased_only_without_percent(self):
        sql = """SELECT strftime('%Y', 'now') FROM t WHERE c = "Aaron Allen" AND k = 'Invoice' AND n LIKE '%Ab%' AND x = 'it''S'"""
        self.assertEqual(booksql.normalise_literals(sql),
                         """SELECT strftime('%Y', 'now') FROM t WHERE c = "aaron allen" AND k = 'invoice' AND n LIKE '%Ab%' AND x = 'it''s'""")
        self.assertFalse(booksql.text_is_lowercase(self.dbpath))

    def test_lowercase_db_normalises_reference_and_prediction(self):
        path, data = self.lowercase_db()
        self.assertTrue(booksql.text_is_lowercase(path))
        task = booksql.Task(path, data[3:], '2023-04-26')
        self.assertEqual(task.gold[data[3]['id']], [(10.0,)])
        self.assertTrue(task.metadata['text_values_lowercase'])
        self.assertEqual(task.metadata['literal_normalisation'], booksql.LITERAL_NORMALISATION)
        score = task.score({'raw_response': "SELECT total(amount) FROM txn WHERE customer = 'Aaron Allen' AND kind = 'invoice'",
                            'gold_answer': data[3]['query'], 'question_id': data[3]['id']})
        self.assertTrue(score['correct_strict'])
        self.assertIn("'aaron allen'", score['executed_sql'])
        self.assertEqual(score['scoring_version'], booksql.SCORING_VERSION)
        # Uppercase data: no normalisation, so 'A' and 'a' still differ.
        plain = booksql.Task(self.dbpath, self.data, '2024-02-29')
        self.assertFalse(plain.normalise)
        self.assertIsNone(plain.metadata['literal_normalisation'])

    def test_uninformative_references_rejected_and_skipped(self):
        path, data = self.lowercase_db()
        for item, kind in ((data[0], 'prázdny'), (data[1], 'iba NULL')):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, kind):
                booksql.Task(path, [item], '2023-04-26')
        selected, skipped = booksql.select_informative(path, data, 2, '2023-04-26')
        self.assertEqual([i['id'] for i in selected], [data[3]['id'], data[4]['id']])
        self.assertEqual(skipped, {'empty': 1, 'all_null': 1, 'error': 1})
        with self.assertRaisesRegex(ValueError, 'iba 3'):
            booksql.select_informative(path, data, 4, '2023-04-26')

    def test_runner_and_launcher_sample_only_informative_questions(self):
        path, data = self.lowercase_db()
        datafile = self.root / 'lower.json'
        out = self.root / 'output'
        argv = ['runner', '--dataset', 'booksql', '--data', str(datafile), '--database', str(path),
                '--sql-now', '2023-04-26', '--n', '2', '--validate-only', '--outdir', str(out)]
        with patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(runner.main(), 0)
        self.assertIn("'empty': 1", printed.getvalue())
        self.assertIn('Normalizácia literálov: áno', printed.getvalue())
        common = ['--dataset', 'booksql', '--data', str(datafile), '--database', str(path),
                  '--sql-now', '2023-04-26', '--n', '3', '--outdir', str(out)]
        bench = launch.arguments(common + ['--mode', 'benchmark'])
        ids = launch.benchmark_sample(bench)
        self.assertEqual(sorted(ids), sorted(d['id'] for d in data[3:]))
        self.assertEqual(ids, launch.benchmark_sample(launch.arguments(common + ['--mode', 'benchmark'])))
        quick = launch.arguments(common + ['--mode', 'quick'])
        launch.check_config(quick)
        self.assertEqual(quick.booksql_selected['ids'], [d['id'] for d in data[3:]])
        self.assertEqual(quick.booksql_selected['order'], 'file_order')

    def test_analysis_reads_old_scoring_version_with_warning(self):
        task = booksql.Task(self.dbpath, self.data[:1], '2024-02-29')
        path = self.root / 'run'
        path.mkdir()
        row = {'idx': 0, 'question_id': self.data[0]['id'], 'raw_response': 'SELECT sum(amount) FROM txn',
               'gold_answer': self.data[0]['query'], 'error': None, 't_start': 1, 't_end': 2,
               'ttft_s': .1, 'total_s': 1, 'output_tokens': 5}
        (path / 'requests.jsonl').write_text(json.dumps(row) + '\n')
        (path / 'run.json').write_text(json.dumps({
            'dataset': {'name': 'booksql', 'n': 1, 'question_ids': [row['question_id']], 'database': task.metadata},
            'settings': {'prompt_variant': 'sql'}, 'status': {'state': 'completed'}}))
        booksql.score_run(task, path)
        saved = json.loads((path / 'evaluation.json').read_text())
        saved['scoring_version'] = 'booksql-execution-1.0'
        (path / 'evaluation.json').write_text(json.dumps(saved))
        _, summary, _, eligible = analyza.analyse_run(path)
        self.assertEqual(summary['scoring_verzia'], 'booksql-execution-1.0')
        self.assertIn('Staršie BookSQL skóre', summary['upozornenia'])
        saved['scoring_version'] = 'booksql-execution-9.9'
        (path / 'evaluation.json').write_text(json.dumps(saved))
        _, summary, _, _ = analyza.analyse_run(path)
        self.assertIsNone(summary['presnost_execution'])

    def test_launcher_dry_run_with_real_sql_preflight_has_no_side_effects(self):
        out = self.root / 'output'
        argv = ['--dataset', 'booksql', '--data', str(self.datafile), '--database', str(self.dbpath),
                '--sql-now', '2024-02-29', '--mode', 'benchmark', '--n', '2', '--dry-run', '--outdir', str(out)]
        with patch.object(launch, 'ensure_ollama') as service, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(launch.main(argv), 0)
            service.assert_not_called()
        self.assertFalse(out.exists())
        args = launch.arguments(argv)
        plan = launch.build_plan(args, out, args.config)
        self.assertEqual(launch.command_value(plan[0]['command'], '--dataset'), 'booksql')
        self.assertEqual(launch.command_value(plan[0]['command'], '--sql-now'), '2024-02-29')
        self.assertEqual(launch.benchmark_sample(args), launch.benchmark_sample(args))

    def test_validate_only_does_not_start_models_or_create_output(self):
        out = self.root / 'output'
        argv = ['runner', '--dataset', 'booksql', '--data', str(self.datafile), '--database', str(self.dbpath),
                '--sql-now', '2024-02-29', '--n', '2', '--validate-only', '--outdir', str(out)]
        with patch.object(sys, 'argv', argv), patch.object(runner, 'prepare_frameworks') as services, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main(), 0)
            services.assert_not_called()
        self.assertFalse(out.exists())

    def test_resume_restores_sql_options_and_rejects_changed_database(self):
        series = self.root / 'series'
        (series / 'behy').mkdir(parents=True)
        args = launch.arguments(['--dataset', 'booksql', '--data', str(self.datafile),
                                 '--database', str(self.dbpath), '--sql-now', '2024-02-29',
                                 '--mode', 'benchmark', '--n', '2', '--sql-timeout', '2'])
        launch.check_config(args)
        (series / 'config.json').write_text(args.config.read_text())
        manifest = {'series_id': 'test', 'status': 'failed', 'mode': 'benchmark',
                    'dataset': args.dataset_metadata, 'analysis_dir': str(self.root / 'analysis'),
                    'steps': launch.build_plan(args, series / 'behy', series / 'config.json')}
        (series / 'seria.json').write_text(json.dumps(manifest))
        resumed = launch.arguments(['--resume', str(series), '--dry-run'])
        launch.prepare_resume(resumed)
        self.assertEqual(resumed.dataset, 'booksql')
        self.assertEqual(resumed.sql_now, '2024-02-29')
        self.assertEqual(resumed.sql_timeout, 2)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(launch.main(['--resume', str(series), '--dry-run']), 0)
        with contextlib.closing(sqlite3.connect(self.dbpath)) as con:
            con.execute("INSERT INTO txn VALUES ('Changed',100)")
            con.commit()
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(launch.main(['--resume', str(series), '--dry-run']), 1)
        self.assertIn('zmenili', errors.getvalue())

    def test_runner_scores_after_unload_and_analysis_reads_sidecar(self):
        events = []
        task = booksql.Task(self.dbpath, self.data[:1], '2024-02-29')
        real_score = task.score
        def score(row):
            self.assertEqual(events[-1], 'unloaded')
            return real_score(row)
        task.score = score
        args = SimpleNamespace(prompt='answer', max_tokens=64, outdir=str(self.root / 'runs'),
                               note='test', reps=1, interval=.2, sensor_interval=1, no_monitor=True,
                               quiet=True, order='rotate', power=False, startup_timeout=1, warmup=0,
                               booksql_task=task)
        fw = dict(api='ollama', name='mock', model='mock', base_url='http://unused')
        result = {**runner.EMPTY_RESULT, 'content': 'SELECT total(amount) FROM txn', 'total': .1,
                  'ttft': .01, 'out_tokens': 10, 'token_source': 'ollama'}
        server = dict(memory=None, version='mock', file=None, sha256=None, details=None, revision=None, size=None)
        with patch.dict(runner.CLIENTS, ollama=lambda *a: result), \
             patch.object(runner, 'start_server', return_value=None), \
             patch.object(runner, 'stop_server', side_effect=lambda *a: events.append('unloaded')), \
             patch.object(runner, 'server_details', return_value=server), \
             patch.object(runner, 'model_already_loaded', return_value=False), \
             contextlib.redirect_stdout(io.StringIO()):
            outcome = runner.run_one(fw, 1, self.data[:1], None, args, {}, {'slug': 'test'}, {},
                                     {'name': 'booksql', 'n': 1, 'question_ids': [self.data[0]['id']],
                                      'database': task.metadata})
        self.assertEqual(outcome['state'], 'completed')
        self.assertEqual(outcome['correct'], 1)
        path = Path(args.outdir) / outcome['run_id']
        raw = json.loads((path / 'requests.jsonl').read_text())
        self.assertIsNone(raw['correct_strict'])
        _, summary, details, eligible = analyza.analyse_run(path)
        self.assertTrue(eligible)
        self.assertEqual(summary['presnost_execution'], 1)
        self.assertEqual(details[0]['parsed_answer'], 'SELECT total(amount) FROM txn')
        self.assertNotIn('mierku percent', summary['upozornenia'])
        # A changed raw answer must invalidate the sidecar instead of silently reusing it.
        raw['raw_response'] = 'SELECT 999'
        (path / 'requests.jsonl').write_text(json.dumps(raw) + '\n')
        _, summary, _, eligible = analyza.analyse_run(path)
        self.assertFalse(eligible)
        self.assertIsNone(summary['presnost_execution'])


if __name__ == '__main__':
    unittest.main()
