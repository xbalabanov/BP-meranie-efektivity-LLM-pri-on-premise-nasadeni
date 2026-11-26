import csv
import io
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skripty'))
import analyza
import compare_frameworks as runner
from finqa_scoring import evaluate, parse_answer, numeric_match


class ScoringTests(unittest.TestCase):
    def test_answer_only_format(self):
        score = evaluate('Final answer: 5', 5, 'answer')
        self.assertTrue(score['correct_strict'])
        self.assertFalse(score['format_ok'])
    def test_never_grabs_intermediate_number(self):
        self.assertIsNone(parse_answer('Revenue 200, costs 100; profit 100')[0])
        self.assertIsNone(parse_answer('Final answer: 2 + 3 = 5')[0])
        self.assertIsNone(parse_answer('Final answer: 5\nActually 6')[0])

    def test_valid_formats(self):
        for raw, expected in [('**Final answer: -1,234.5**', -1234.5),
                              ('Final answer: .5', .5), ('Final answer: 1e-3', .001),
                              ('Final answer: YES.', 'yes')]:
            self.assertEqual(parse_answer(raw)[0], expected)
        self.assertEqual(parse_answer('42', 'answer')[0], 42)
        self.assertIsNone(parse_answer('1,23', 'answer')[0])
        self.assertIsNone(parse_answer('1e999', 'answer')[0])

    def test_scale_is_separate(self):
        row = evaluate('Final answer: 14.46', .14464)
        self.assertFalse(row['correct_strict'])
        self.assertTrue(row['correct_normalised'])
        self.assertTrue(row['scale_only'])
        self.assertFalse(numeric_match(1, 'yes'))
        self.assertFalse(numeric_match(float('inf'), 10))
        self.assertTrue(numeric_match(0, 0))
        self.assertFalse(numeric_match(.0001, 0))


class EnergyTests(unittest.TestCase):
    def test_clipping_and_trapezoid(self):
        samples = [{'t': t, 'power_w': 10 * t} for t in range(3)]
        energy, coverage = analyza.integrate_power(samples, [(.5, 1.5)], 2)
        self.assertAlmostEqual(energy, 10)
        self.assertEqual(coverage, 1)

    def test_overlap_not_double_counted(self):
        samples = [{'t': t, 'power_w': 10} for t in range(4)]
        self.assertEqual(analyza.integrate_power(samples, [(0, 2), (1, 3)], 2), (30, 1))

    def test_missing_stale_and_partial_are_not_zero(self):
        for samples in ([], [{'t': 0, 'power_w': ''}],
                        [{'t': 0, 'power_w': 10}, {'t': 10, 'power_w': 10}]):
            self.assertIsNone(analyza.integrate_power(samples, [(0, 10)], 1)[0])
        energy, coverage = analyza.integrate_power([{'t': 1, 'power_w': 10}, {'t': 2, 'power_w': 10}], [(0, 3)], 2)
        self.assertIsNone(energy)
        self.assertAlmostEqual(coverage, 1 / 3)

    def test_cached_sensor_values_do_not_create_samples(self):
        samples = [{'t': t, 'power_t': 0, 'power_w': 10} for t in range(10)]
        self.assertIsNone(analyza.integrate_power(samples, [(0, 9)], 1)[0])


class AnalysisTests(unittest.TestCase):
    def make_run(self, path, state='completed'):
        meta = {'run_id': 'test', 'dataset': {'n': 2, 'question_ids': ['a', 'b']},
                'settings': {'prompt_variant': 'cot', 'monitor_interval_s': .2},
                'status': {'state': state}}
        (path / 'run.json').write_text(json.dumps(meta))
        rows = [dict(question_id='a', raw_response='Final answer: 10', gold_answer=10,
                     t_start=0, t_end=2, total_s=2, ttft_s=.5, out_tokens=4,
                     token_source='chunks', error=None),
                dict(question_id='b', raw_response='', gold_answer=0,
                     t_start=2, t_end=5, total_s=None, error='timeout')]
        (path / 'requests.jsonl').write_text('\n'.join(json.dumps(r) for r in rows))

    def test_error_time_and_denominator_and_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp); self.make_run(path)
            _, summary, _, eligible = analyza.analyse_run(path)
            self.assertEqual(summary['presnost_striktna'], .5)
            self.assertEqual(summary['cas_na_spravnu_striktne_s'], 5)
            self.assertIsNone(summary['generovanie_tok_s'])
            self.assertIsNone(summary['energia_J'])
            self.assertTrue(eligible)

    def test_torn_json_line_preserves_completed_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp); self.make_run(path, 'running')
            with (path / 'requests.jsonl').open('a') as f: f.write('\n{"broken":')
            result = analyza.analyse_run(path)
            self.assertEqual(result[1]['pokusy'], 2)
            self.assertEqual(result[1]['stav'], 'incomplete')
            self.assertFalse(result[3])
            self.assertEqual(analyza.aggregate([result]), [])

    def test_pilot_regression(self):
        path = ROOT / 'vysledky/2026-10-15_194018_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1'
        if not path.exists(): self.skipTest('lokálny pilot nie je v checkout-e')
        summary = analyza.analyse_run(path)[1]
        self.assertEqual(summary['spravne_striktne'], 5)
        self.assertEqual(summary['spravne_normalizovane'], 8)
        self.assertAlmostEqual(summary['cas_poziadaviek_s'], 87.6734)
        self.assertIsNone(summary['energia_J'])

    def test_september_reference(self):
        rows = analyza.legacy_summary(ROOT / 'stare_vysledky/pilot_2026-09')
        by_name = {r['subor']: r for r in rows}
        if not rows: self.skipTest('historické CSV nie sú v checkout-e')
        self.assertEqual(by_name['vysledky_gemma4_e4b_cot_think-off.csv']['presnost_povodna'], .6)
        self.assertEqual(by_name['vysledky_gemma4_e4b_answer_think-on.csv']['presnost_povodna'], .8)


class MonitorTests(unittest.TestCase):
    def test_permission_error_keeps_other_sensors(self):
        mon = runner.Monitor('unused', ['server'], False, enabled=False)
        mon.psutil = Mock()
        mon.psutil.process_iter.side_effect = PermissionError('sandbox')
        mon.psutil.virtual_memory.return_value.used = 1024 ** 2
        mon.psutil.cpu_percent.return_value = 10
        row = mon._sample()
        self.assertIsNone(row['proc_rss_mb'])
        self.assertEqual(row['sys_mem_mb'], 1)
        self.assertIn('processes', mon.diagnostics()['sensor_errors'])

    def test_slow_sampler_never_catches_up_in_burst(self):
        mon = runner.Monitor('unused', [], False, enabled=False)
        mon._stop = Mock()
        mon._stop.is_set.side_effect = [False, True]
        mon._sample = Mock(return_value={'t': 1})
        # Sample takes 1 s while interval is .2 s: next deadline must be in future.
        with patch.object(runner.time, 'perf_counter', side_effect=[0, 0, 1, 1, 1, 1, 1]):
            mon._loop(io.StringIO())
        self.assertAlmostEqual(mon._stop.wait.call_args.args[0], .2)

    def test_off_never_initialises_sensors(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(runner.subprocess, 'Popen') as popen:
            mon = runner.Monitor(Path(tmp) / 'm.csv', [], False, enabled=False)
            mon.start(); mon.stop()
            self.assertIsNone(mon.psutil)
            self.assertEqual(mon.samples, 0)
            popen.assert_not_called()

    def test_ioreg_cadence(self):
        mon = runner.Monitor('unused', [], False, enabled=False)
        mon._ioreg = True
        mon._ioreg_stats = Mock(return_value={'gpu_mem_mb': 100})
        with patch.object(runner.time, 'monotonic', side_effect=[10, 10, 10.2, 10.4, 10.6, 10.8, 11, 11]):
            rows = [mon._sample() for _ in range(6)]
        self.assertEqual(mon._ioreg_stats.call_count, 2)
        self.assertIsNone(rows[1]['gpu_mem_mb'])

    def test_empty_process_list_is_cached(self):
        mon = runner.Monitor('unused', ['server'], False, enabled=False)
        mon.psutil = Mock(); mon.psutil.process_iter.return_value = []
        with patch.object(runner.time, 'monotonic', side_effect=[10, 10.2, 10.4, 12.1]):
            for _ in range(4): self.assertIsNone(mon._proc_rss_mb())
        self.assertEqual(mon.psutil.process_iter.call_count, 2)


class RunnerTests(unittest.TestCase):
    def test_persistent_start_failure_and_interrupt_stop_the_created_process(self):
        fw = dict(name='mlx-lm', start_cmd='fake-server', api='openai', base_url='http://unused')
        proc = Mock(); proc.poll.return_value = None
        for result in (False, KeyboardInterrupt()):
            with self.subTest(result=result), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(runner, 'port_in_use', return_value=False), \
                 patch.object(runner.subprocess, 'Popen', return_value=proc), \
                 patch.object(runner, 'wait_until_up', return_value=result,
                              side_effect=result if isinstance(result, BaseException) else None), \
                 patch.object(runner, 'stop_server') as cleanup:
                with self.assertRaises((RuntimeError, KeyboardInterrupt)):
                    runner.start_server(fw, tmp, 1)
                cleanup.assert_called_once_with(fw, proc)

    def test_existing_server_is_not_adopted_or_killed(self):
        fw = dict(name='mlx-lm', start_cmd='fake-server', api='openai', base_url='http://unused')
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(runner, 'port_in_use', return_value=True), \
             patch.object(runner.subprocess, 'Popen') as popen:
            with self.assertRaises(runner.CleanupError): runner.prepare_frameworks([fw])
            with self.assertRaises(runner.CleanupError): runner.start_server(fw, tmp, 1)
            popen.assert_not_called()

    @unittest.skipUnless(runner.os.name == 'posix', 'POSIX process groups')
    def test_cleanup_waits_for_child_even_after_shell_exited(self):
        proc = Mock(pid=12345); proc.poll.return_value = 0
        # Shell is already dead, but its child survives SIGTERM until the second check.
        calls = []
        checks = iter([True, True, False])
        def killpg(pid, sig):
            calls.append(sig)
            if sig == 0 and not next(checks): raise ProcessLookupError()
        with patch.object(runner.os, 'killpg', side_effect=killpg), patch.object(runner.time, 'sleep'):
            runner.stop_process_group(proc)
        self.assertEqual(calls, [0, runner.signal.SIGTERM, 0, 0])

    @unittest.skipUnless(runner.os.name == 'posix', 'POSIX process groups')
    def test_transient_permission_error_during_group_exit_is_not_success(self):
        proc = Mock(pid=12345); proc.poll.return_value = 0
        with patch.object(runner.os, 'killpg', side_effect=[None, None, PermissionError(),
                                                          ProcessLookupError()]) as kill, \
             patch.object(runner.time, 'sleep') as wait:
            runner.stop_process_group(proc)
        self.assertEqual(kill.call_count, 4)
        wait.assert_called_once_with(.25)

    def test_ollama_unload_waits_for_empty_ps_and_does_not_generate(self):
        fw = dict(name='ollama', api='ollama', base_url='http://unused')
        models = [{'name': 'first'}, {'name': 'second'}]
        with patch.object(runner, 'port_in_use', return_value=True), \
             patch.object(runner, 'http_json', side_effect=[{'models': models}, {'done': True},
                          {'done': True}, {'models': models}, {'models': []}]) as http, \
             patch.object(runner.time, 'sleep'):
            runner.unload_service_models(fw)
        requests = [call for call in http.call_args_list if call.args[0].endswith('/generate')]
        self.assertEqual(len(requests), 2)
        for call in requests:
            self.assertEqual(call.args[1]['keep_alive'], 0)
            self.assertNotIn('prompt', call.args[1])
        self.assertTrue(http.call_args.args[0].endswith('/api/ps'))

    def test_missing_model_status_is_not_treated_as_empty_memory(self):
        fw = dict(name='ollama', api='ollama', base_url='http://unused')
        with patch.object(runner, 'port_in_use', return_value=True), \
             patch.object(runner, 'http_json', return_value=None):
            with self.assertRaises(runner.CleanupError): runner.unload_service_models(fw)

    def test_lmstudio_unload_verified_even_with_http_server_down(self):
        fw = dict(name='lmstudio', api='openai', base_url='http://unused')
        with patch.object(runner, 'control_command', side_effect=['[{"identifier":"old"}]', '', '[]']) as cli:
            runner.unload_service_models(fw)
        self.assertEqual([call.args[0] for call in cli.call_args_list],
                         [['lms', 'ps', '--json'], ['lms', 'unload', '--all'], ['lms', 'ps', '--json']])

    def test_failed_stop_command_and_release_timeout_are_not_ignored(self):
        with self.assertRaises(runner.CleanupError):
            runner.control_command([sys.executable, '-c', 'raise SystemExit(7)'])
        with self.assertRaises(runner.CleanupError):
            runner.wait_for_release(lambda: False, 'model still loaded', timeout_s=0)

    def test_oneshot_loads_before_health_and_is_not_a_persistent_process(self):
        fw = dict(name='lmstudio', start_cmd='fake-load', start_mode='oneshot', base_url='http://unused', api='openai')
        setup = Mock()
        setup.wait.return_value = 0
        events = []
        setup.wait.side_effect = lambda **kwargs: events.append('loaded') or 0
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(runner.subprocess, 'Popen', return_value=setup) as popen, \
             patch.object(runner, 'is_up', return_value=True), \
             patch.object(runner, 'wait_until_up', side_effect=lambda *args: events.append('health') or True):
            self.assertIsNone(runner.start_server(fw, tmp, 3))
            popen.assert_called_once()
            self.assertEqual(events, ['loaded', 'health'])
            self.assertIsNone(runner.model_already_loaded(fw))

    def test_oneshot_failure_cleans_up_and_never_claims_ready(self):
        fw = dict(name='lmstudio', start_cmd='fake-load', start_mode='oneshot', base_url='http://unused', api='openai')
        for failure in (3, runner.subprocess.TimeoutExpired('fake', 3)):
            setup = Mock()
            if isinstance(failure, Exception): setup.wait.side_effect = failure
            else: setup.wait.return_value = failure
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(runner.subprocess, 'Popen', return_value=setup), \
                 patch.object(runner, 'wait_until_up') as health, patch.object(runner, 'stop_server') as cleanup:
                with self.assertRaises((RuntimeError, runner.subprocess.TimeoutExpired)):
                    runner.start_server(fw, tmp, 3)
                health.assert_not_called()
                cleanup.assert_called_once_with(fw, setup)

    def test_persists_success_failure_and_interrupt(self):
        for mode in ['success', 'error', 'interrupt', 'cleanup_error']:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                args = SimpleNamespace(prompt='cot', max_tokens=64, outdir=tmp, note='test', reps=1,
                                       interval=.2, sensor_interval=1, no_monitor=True, quiet=True,
                                       order='rotate', power=False, startup_timeout=1, warmup=0)
                fw = dict(api='ollama', name='mock', model='mock', base_url='http://unused')
                data = [{'id': str(i), 'qa': {'question': '1+1?', 'exe_ans': 2}} for i in range(3)]
                calls = [0]
                def client(*args):
                    calls[0] += 1
                    if calls[0] > 1:
                        if mode == 'error': raise OSError('mock failure')
                        if mode == 'interrupt': raise KeyboardInterrupt()
                    return {**runner.EMPTY_RESULT, 'content': 'Final answer: 2', 'reasoning': '',
                            'total': .1, 'ttft': .01, 'out_tokens': 2, 'token_source': 'ollama'}
                srv = dict(memory=None, version='mock', file=None, sha256=None,
                           details=None, revision=None, size=None)
                with patch.dict(runner.CLIENTS, ollama=client), patch.object(runner, 'start_server', return_value=None), \
                     patch.object(runner, 'stop_server', side_effect=runner.CleanupError('still loaded')
                                  if mode == 'cleanup_error' else None), \
                     patch.object(runner, 'server_details', return_value=srv), \
                     patch.object(runner, 'model_already_loaded', return_value=False):
                    try:
                        runner.run_one(fw, 1, data, None, args, {}, {'slug': 'test'}, {}, {'n': 3})
                    except KeyboardInterrupt:
                        self.assertEqual(mode, 'interrupt')
                path = next(Path(tmp).iterdir())
                meta = json.loads((path / 'run.json').read_text())
                self.assertEqual(meta['status']['state'], {'success': 'completed', 'error': 'failed',
                                 'interrupt': 'aborted', 'cleanup_error': 'failed'}[mode])
                self.assertEqual(meta['cleanup']['state'], 'failed' if mode == 'cleanup_error' else 'verified')
                rows = [json.loads(line) for line in (path / 'requests.jsonl').read_text().splitlines()]
                if mode == 'error':
                    self.assertEqual(len(rows), 3)
                    self.assertTrue(all(r['total_s'] is not None for r in rows))
                if mode == 'success':
                    self.assertTrue(all(r['correct_strict'] for r in rows))


class StreamingTests(unittest.TestCase):
    def openai(self, chunks):
        stream = io.BytesIO(('\n'.join('data: ' + json.dumps(c) for c in chunks) + '\ndata: [DONE]\n').encode())
        with patch.object(runner, '_post_stream', return_value=stream):
            return runner.run_openai({'model': 'mock', 'base_url': 'http://mock/v1'}, [], 10, 1024)

    def test_no_usage_does_not_invent_tokens(self):
        result = self.openai([{'choices': [{'delta': {'content': 'several tokens'}, 'finish_reason': 'stop'}]}])
        self.assertIsNone(result['out_tokens'])
        self.assertEqual(result['token_source'], 'unavailable')

    def test_usage_after_finish(self):
        result = self.openai([{'choices': [{'delta': {'content': 'ok'}, 'finish_reason': 'stop'}]},
                              {'usage': {'completion_tokens': 2, 'prompt_tokens': 5}}])
        self.assertEqual(result['out_tokens'], 2)
        self.assertEqual(result['token_source'], 'usage')

    def test_interrupted_openai_stream(self):
        with self.assertRaises(RuntimeError):
            self.openai([{'choices': [{'delta': {'content': 'partial'}}]}])

    def test_interrupted_ollama_stream(self):
        stream = io.BytesIO(b'{"message":{"content":"partial"}}\n')
        with patch.object(runner, '_post_stream', return_value=stream), self.assertRaises(RuntimeError):
            runner.run_ollama({'model': 'mock', 'base_url': 'http://mock'}, [], 10, 1024)


if __name__ == '__main__':
    unittest.main()
