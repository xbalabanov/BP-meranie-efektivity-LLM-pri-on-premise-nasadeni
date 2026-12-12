import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skripty'))
import spusti_merania as launch
import compare_frameworks as runner


class PlanTests(unittest.TestCase):
    def test_model_config_without_ollama_is_valid_outside_full_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / 'qwen.json'
            config.write_text(json.dumps({'frameworks': [
                {'name': 'llama.cpp', 'api': 'openai', 'base_url': 'http://x', 'model': 'm'}]}))
            args = launch.arguments(['--mode', 'benchmark', '--config', str(config), '--frameworks', 'llama.cpp'])
            _, _, required = launch.check_config(args)
            self.assertEqual(required, {'llama.cpp'})
            args = launch.arguments(['--mode', 'full', '--config', str(config), '--frameworks', 'llama.cpp'])
            with self.assertRaises(RuntimeError):
                launch.check_config(args)

    def test_extended_sample_keeps_original_prefix_and_is_deterministic(self):
        import rozsir_vzorku
        data = [{'id': str(i)} for i in range(50)]
        base = ['7', '3', '42']
        first = rozsir_vzorku.finqa_sample(data, base, 10, 42)
        self.assertEqual(first[:3], base)
        self.assertEqual(len(set(first)), 10)
        self.assertEqual(first, rozsir_vzorku.finqa_sample(data, base, 10, 42))
        for bad in (['7', '7'], ['nope']):
            with self.assertRaises(ValueError):
                rozsir_vzorku.finqa_sample(data, bad, 10, 42)
        with self.assertRaises(ValueError):
            rozsir_vzorku.finqa_sample(data, base, 51, 42)

    def test_quick_is_two_questions_on_four_frameworks_with_power(self):
        with patch.object(launch.sys, 'platform', 'darwin'):
            args = launch.arguments(['--mode', 'quick'])
        plan = launch.build_plan(args, Path('/tmp/runs'), args.config, mac=True)
        self.assertEqual(args.n, 2)
        self.assertEqual(args.reps, 1)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]['expected_runs'], 4)
        self.assertIn('--power', plan[0]['command'])
        self.assertNotIn('--quiet', plan[0]['command'])
        self.assertEqual(launch.command_value(plan[0]['command'], '--max_tokens'), '2048')

    def test_benchmark_has_twelve_runs_and_a_fixed_random_sample(self):
        with patch.object(launch.sys, 'platform', 'darwin'):
            args = launch.arguments(['--mode', 'benchmark'])
        ids = launch.benchmark_sample(args)
        self.assertEqual(len(ids), 100)
        self.assertEqual(len(set(ids)), 100)
        self.assertEqual(ids, launch.benchmark_sample(args))
        original = [item['id'] for item in json.loads(args.data.read_text())]
        self.assertTrue(set(ids).issubset(original))
        self.assertNotEqual(ids, original[:100])
        args.sample = Path('/tmp/frozen_sample.json')
        self.assertIsNone(launch.benchmark_sample(args))
        plan = launch.build_plan(args, Path('/tmp/runs'), args.config, mac=True)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]['expected_runs'], 12)
        self.assertIn('--power', plan[0]['command'])
        self.assertEqual(launch.command_value(plan[0]['command'], '--sample'), str(args.sample))

    def test_benchmark_rejects_oversized_sample(self):
        args = launch.arguments(['--mode', 'benchmark', '--n', '1000000'])
        with self.assertRaises(RuntimeError):
            launch.benchmark_sample(args)

    def test_new_modes_dry_run_never_start_services_or_write_samples(self):
        for mode in ('quick', 'benchmark'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(launch, 'ensure_ollama') as service, patch.object(launch, 'keep_awake') as awake, \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(launch.main(['--mode', mode, '--dry-run', '--outdir', tmp]), 0)
                self.assertEqual(list(Path(tmp).iterdir()), [])
                service.assert_not_called()
                awake.assert_not_called()

    def test_mac_battery_rejected_before_measurement(self):
        with patch.object(launch.sys, 'platform', 'darwin'), \
             patch.object(launch.subprocess, 'run', return_value=Mock(stdout="Now drawing from 'Battery Power'")):
            with self.assertRaisesRegex(RuntimeError, 'napájaniu'):
                launch.check_ac_power()

    def test_full_mac_plan(self):
        with patch.object(launch.sys, 'platform', 'darwin'):
            args = launch.arguments([])
        plan = launch.build_plan(args, Path('/tmp/runs'), Path('/tmp/config.json'), mac=True)
        self.assertEqual(sum(s['expected_runs'] for s in plan), 20)
        self.assertEqual([s['variant'] for s in plan[:8]], list('ABBAABBA'))
        for i in (0, 3, 4, 7):
            self.assertIn('--no-monitor', plan[i]['command'])
            self.assertNotIn('--power', plan[i]['command'])
        for i in (5, 6, 8):
            self.assertIn('--power', plan[i]['command'])
        self.assertTrue(all('--quiet' in s['command'] for s in plan))

    def test_no_power_and_no_pilot(self):
        args = launch.arguments(['--bez-energie', '--len-rezia'])
        plan = launch.build_plan(args, Path('/tmp/runs'), args.config, mac=True)
        self.assertEqual(len(plan), 4)
        self.assertTrue(all('--power' not in s['command'] for s in plan))

    def test_non_mac_does_not_repeat_nvml_block(self):
        with patch.object(launch.sys, 'platform', 'linux'):
            args = launch.arguments([])
        plan = launch.build_plan(args, Path('/tmp/runs'), args.config, mac=False)
        self.assertEqual(len(plan), 5)
        self.assertEqual(args.frameworks, ['llama.cpp', 'ollama'])
        self.assertEqual(sum(s['expected_runs'] for s in plan), 10)
        self.assertTrue(all('--power' not in s['command'] for s in plan))

    def test_dry_run_has_no_side_effects(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(launch, 'ensure_ollama') as service, \
             patch.object(launch, 'run_child') as child, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(launch.main(['--dry-run', '--outdir', tmp]), 0)
            self.assertEqual(list(Path(tmp).iterdir()), [])
            service.assert_not_called()
            child.assert_not_called()


class ExecutionTests(unittest.TestCase):
    def fixture(self, directory, name='test', state='completed', empty=False):
        folder = directory / name
        folder.mkdir(parents=True)
        meta = {'run_id': name, 'dataset': {'n': 1, 'question_ids': ['q']},
                'settings': {'prompt_variant': 'cot', 'system_prompt': 'decimal ratios'},
                'status': {'state': state, 'error_count': 0}, 'framework': {'name': 'mock'}}
        row = {'question_id': 'q', 'raw_response': 'Final answer: 1', 'gold_answer': 1,
               'total_s': 2, 'ttft_s': 1, 't_start': 1, 't_end': 3, 'out_tokens': 4,
               'in_tokens': 5, 'token_source': 'usage'}
        (folder / 'run.json').write_text(json.dumps(meta))
        (folder / 'requests.jsonl').write_text('' if empty else json.dumps(row) + '\n')
        return folder

    def test_semantic_failure_stops_even_with_zero_exit(self):
        for state, empty in [('failed', False), ('completed', True)]:
            with self.subTest(state=state, empty=empty), tempfile.TemporaryDirectory() as tmp, \
                 contextlib.redirect_stdout(io.StringIO()):
                path = Path(tmp)
                steps = [{'name': x, 'command': ['mock'], 'expected_runs': 1, 'status': 'pending'} for x in ['one', 'two']]
                def execute(cmd):
                    self.fixture(path, state=state, empty=empty)
                    return 0
                mock = Mock(side_effect=execute)
                result = launch.execute_plan(steps, path, {'steps': steps}, path / 'series.json', execute=mock)
                self.assertEqual(result, 1)
                self.assertEqual(mock.call_count, 1)
                self.assertEqual(steps[1]['status'], 'pending')

    def test_interrupt_stops_sequence(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            steps = [{'name': x, 'command': ['mock'], 'expected_runs': 1, 'status': 'pending'} for x in ['one', 'two']]
            execute = Mock(return_value=130)
            code = launch.execute_plan(steps, Path(tmp), {'steps': steps}, Path(tmp) / 'series.json', execute=execute)
            self.assertEqual(code, 130)
            self.assertEqual(steps[0]['status'], 'interrupted')
            self.assertEqual(execute.call_count, 1)

    def test_ctrl_c_keeps_terminal_and_does_not_interrupt_cleanup_twice(self):
        child = Mock()
        child.wait.side_effect = [KeyboardInterrupt(), 130]
        child.poll.return_value = None
        with patch.object(launch.subprocess, 'Popen', return_value=child) as popen, \
             patch.object(launch.os, 'killpg') as signal_group, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(launch.run_child(['mock']), 130)
            if launch.os.name == 'posix':
                signal_group.assert_not_called()
                self.assertFalse(popen.call_args.kwargs.get('start_new_session', False))
                self.assertNotIn('process_group', popen.call_args.kwargs)
            self.assertEqual(child.wait.call_count, 2)

    @unittest.skipUnless(launch.os.name == 'posix', 'POSIX process groups')
    def test_force_cleanup_never_signals_shared_group(self):
        child = Mock()
        child.poll.return_value = None
        child.wait.side_effect = [KeyboardInterrupt(), launch.subprocess.TimeoutExpired('mock', 45), 0]
        with patch.object(launch.subprocess, 'Popen', return_value=child), \
             patch.object(launch.os, 'killpg') as signal_group, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(launch.run_child(['mock']), 130)
            signal_group.assert_not_called()
            child.terminate.assert_called_once()

    def test_complete_sequence_analyses_only_after_measurements(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            args = launch.arguments(['--len-rezia', '--bez-energie'])
            runs, output = root / 'behy', root / 'analysis'
            runs.mkdir(); output.mkdir()
            steps = launch.build_plan(args, runs, args.config, mac=True)
            order = []
            def execute(cmd):
                label = cmd[cmd.index('--note') + 1]
                order.append(label)
                self.fixture(runs, label)
                return 0
            code = launch.execute_plan(steps, runs, {'steps': steps}, root / 'seria.json', execute=execute)
            self.assertEqual(code, 0)
            self.assertEqual(order, ['zaklad_A1', 'zaklad_B1', 'zaklad_B2', 'zaklad_A2'])
            launch.write_overhead_report(steps, runs, output)
            import csv
            with (output / 'rezia.csv').open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 3)
            self.assertTrue(all(float(r['rozdiel_percent']) == 0 for r in rows))

    def test_incomplete_block_has_no_overhead_estimate(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = launch.arguments(['--len-rezia', '--bez-energie'])
            steps = launch.build_plan(args, Path(tmp), args.config, mac=True)
            launch.write_overhead_report(steps, Path(tmp), Path(tmp))
            self.assertIn('neúplný blok', (Path(tmp) / 'rezia.md').read_text())

    def test_analyser_discovers_nested_series(self):
        import analyza
        import csv
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            self.fixture(root / 'vysledky' / 'series' / 'behy')
            with patch.object(sys, 'argv', ['analyza', '--input', str(root / 'vysledky'), '--out', str(root / 'out')]):
                analyza.main()
            with (root / 'out/suhrn.csv').open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['spravne_striktne'], '1')


class ExitStatusTests(unittest.TestCase):
    def test_benchmark_propagates_failures_and_interrupt(self):
        for state, errors, expected in [('completed', 0, 0), ('failed', 0, 1), ('completed', 1, 1), ('interrupt', 0, 130)]:
            with self.subTest(state=state, errors=errors), tempfile.TemporaryDirectory() as tmp, \
                 contextlib.redirect_stdout(io.StringIO()):
                result = dict(state=state, errors=errors, answered=1, attempted=1, correct=1,
                              framework='ollama', rep=1, run_id='test', cleanup_failed=False)
                with patch.object(sys, 'argv', ['compare', '--only', 'ollama', '--reps', '1', '--outdir', tmp]), \
                     patch.object(runner, 'run_one', side_effect=KeyboardInterrupt() if state == 'interrupt' else None, return_value=result), \
                     patch.object(runner, 'prepare_frameworks'), \
                     patch.object(runner, 'platform_info', return_value={'hostname': 'test', 'chip': 'test', 'ram_gb': 16}), \
                     patch.object(runner, 'script_version', return_value={'git_dirty': False}):
                    self.assertEqual(runner.main(), expected)

    def test_cleanup_failure_stops_before_next_framework_and_rep(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
             patch.object(sys, 'argv', ['compare', '--only', 'llama.cpp,ollama', '--reps', '3', '--outdir', tmp]), \
             patch.object(runner, 'prepare_frameworks'), \
             patch.object(runner, 'platform_info', return_value={'hostname': 'test', 'chip': 'test', 'ram_gb': 16}), \
             patch.object(runner, 'script_version', return_value={'git_dirty': False}), \
             patch.object(runner, 'run_one', return_value=dict(state='failed', errors=0, answered=2,
                          attempted=2, correct=2, framework='llama.cpp', rep=1, run_id='test',
                          cleanup_failed=True)) as run:
            self.assertEqual(runner.main(), 1)
            run.assert_called_once()


class ResumeTests(unittest.TestCase):
    def make_series(self, directory):
        series = Path(directory)
        runs = series / 'behy'
        runs.mkdir()
        with patch.object(launch.sys, 'platform', 'darwin'):
            args = launch.arguments([])
        (series / 'config.json').write_text(args.config.read_text())
        steps = launch.build_plan(args, runs, series / 'config.json', mac=True)
        for i, step in enumerate(steps[:5]):
            folder = runs / f'old_{i}'
            folder.mkdir()
            (folder / 'run.json').write_text('{}')
            step.update(status='completed', runs=[folder.name], returncode=0)
        steps[5].update(status='failed', returncode=1, problems=['sudo'])
        manifest = {'series_id': 'test', 'status': 'failed', 'steps': steps,
                    'analysis_dir': str(series / 'out')}
        (series / 'seria.json').write_text(json.dumps(manifest))
        return series, manifest

    def test_resume_restarts_whole_energy_block_preserving_old_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            series, original = self.make_series(tmp)
            args = launch.arguments(['--resume', str(series)])
            _, manifest = launch.prepare_resume(args)
            steps = manifest['steps']
            self.assertTrue(all(s['status'] == 'completed' for s in steps[:4]))
            self.assertTrue(all(s['status'] == 'pending' for s in steps[4:]))
            self.assertEqual(sum(s['expected_runs'] for s in steps[4:]), 16)
            self.assertEqual(steps[4]['previous_attempts'][0]['runs'], ['old_4'])
            self.assertTrue((series / 'behy/old_4/run.json').exists())
            self.assertEqual(json.loads((series / 'seria.json').read_text()), original)
            self.assertEqual(args.config, (series / 'config.json').resolve())

    def test_resume_dry_run_never_writes_or_starts_processes(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            series, _ = self.make_series(tmp)
            before = {str(p): p.read_bytes() for p in series.rglob('*') if p.is_file()}
            with patch.object(launch, 'ensure_ollama') as service, patch.object(launch, 'run_child') as child:
                self.assertEqual(launch.main(['--resume', str(series), '--dry-run']), 0)
                service.assert_not_called()
                child.assert_not_called()
            after = {str(p): p.read_bytes() for p in series.rglob('*') if p.is_file()}
            self.assertEqual(before, after)

    def test_resume_cannot_silently_change_experiment_parameters(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            launch.arguments(['--resume', '/tmp/example', '--n', '20'])
        self.assertEqual(cm.exception.code, 2)

    def test_completed_steps_are_not_executed_again(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            steps = [{'status': 'completed', 'name': 'done'}]
            execute = Mock()
            self.assertEqual(launch.execute_plan(steps, Path(tmp), {}, Path(tmp) / 'state.json', execute), 0)
            execute.assert_not_called()


if __name__ == '__main__':
    unittest.main()
