"""All requests are synthetic. Worker calls are simulated or deterministic."""
from tests import Case, patch, json, sys, Path, shutil
from tests.test_scheduler import D
from omega import config, views, vessel, skill_catalog
from omega.types import Blocked
import hashlib
import subprocess
import unittest


class Vessel(Case):
    def setUp(self):
        super().setUp()
        self.v = vessel.Session(self.root, self.cfg, self.db)
        self.send = self.v.handle
        self.telemetry = self.enterContext(patch('omega.resources.telemetry', return_value=D))
        self.enterContext(patch('omega.discovery.executable', return_value='C:/fixture.exe'))
        self.enterContext(patch('omega.adapters.base.executable', return_value='C:/fixture.exe'))
        self.enterContext(patch('omega.discovery.weight', return_value=Path('mock.gguf')))
        self.enterContext(patch('omega.adapters.llamacpp.weight', return_value=Path('mock.gguf')))
        self.worker = self.enterContext(patch('omega.controller.win.managed',
                                         return_value=(0, 'OMEGA_FINAL: sample', '', None)))

    def test_no_task_until_available(self):
        self.assertIn('Ready', self.send('/plan hello'))
        self.send('/model qwen3')  # still at the 6K default context; Gemma's 16K budget exceeds the input limit
        self.assertIn('Shorten', self.send('/plan ' + 'a'*12000))
        with self.assertRaisesRegex(Blocked, 'local_context_budget'):
            self.send('/enqueue ' + 'a'*12000)
        self.send('/model gemma')
        self.telemetry.return_value = dict(D, resident=1)
        self.assertIn('resident', self.send('sample'))
        self.assertIn('resident', self.v.home(42))
        self.assertEqual(0, self.sql('select count(*) from tasks'))
        self.worker.assert_not_called()

    def test_local_command_literals(self):
        original = ' hello\nworld '
        self.assertIn(hashlib.sha256(original.encode()).hexdigest(), self.send('/sha256 ' + original))
        self.assertIn('COMPLETED', self.send('/stats hello'))
        self.assertIn('task.completed', self.send('/events'))
        self.assertIn('"words":1', self.send('/result'))
        self.assertIn('FAILED', self.send('/json invalid'))
        self.assertIn('COMPLETED', self.send('/json {"a":true}'))
        self.worker.assert_not_called()

    def test_no_command_interpreter_or_marker(self):
        for text in ('/shell dir', '/unknown x', '-', '/ask -', '/stats -', '/new and more', '/exit now'):
            with self.assertRaises(Blocked):
                self.send(text)
        self.assertIn('VERIFYING', self.send('/ask /literal'))
        self.assertIn('/literal', self.worker.call_args.args[0][-1])

    def test_mode_restrictions(self):
        self.send('/model codex')
        self.send('/mode offline')
        self.assertEqual(self.v.model, 'gemma')
        with self.assertRaises(Blocked):
            self.send('/model claude')
        self.assertIn('qwen4', self.send('/model qwen4'))
        self.assertIn('VERIFYING', self.send('local request'))
        self.assertEqual('llamacpp', self.sql('select adapter_id from attempts'))

    def test_cloud_denied_no_send(self):
        self.send('/model claude')
        self.assertIn('Nothing sent', self.send('/plan sample'))
        for text in ('sample', '/enqueue sample', 'password=synthetic', '/follow sample'):
            with self.assertRaises(Blocked):
                self.send(text)
        self.assertEqual(0, self.sql('select count(*) from tasks'))
        self.assertIn('COMPLETED', self.send('/stats local'))
        self.assertEqual('deterministic', self.sql('select adapter_id from attempts'))
        self.worker.assert_not_called()

    def test_cloud_each_send_and_follow(self):
        self.worker.return_value = (0, '{"result":"verified sample"}', '', None)
        decisions = []
        self.v.confirm = lambda q: decisions.append(q) is None
        self.send('/model claude')
        self.assertIn('VERIFYING', self.send('first'))
        with self.assertRaises(Blocked):
            self.send('/follow second')
        self.assertIn('COMPLETED', self.send('/accept'))
        self.send('/follow second')
        self.assertIn('Previous answer:\nverified sample', self.worker.call_args.args[1])
        self.assertIn('one prior exchange', decisions[-1])
        self.send('fresh')
        self.assertNotIn('Previous answer', self.worker.call_args.args[1])
        self.assertEqual(4, len(decisions))
        self.assertEqual(3, self.worker.call_count)
        data = next(x for x in views.agents(self.db, self.cfg) if x['name'] == 'claude')
        self.assertEqual((3, 1, 2), (data['measurements'], data['accepted'], data['unscored']))
        self.assertEqual('unknown', data['quota'])

    def test_no_context_crossover(self):
        self.v.confirm = lambda q: True
        self.send('first')
        self.send('/accept')
        self.send('/model codex')
        with self.assertRaises(Blocked):
            self.send('/follow sample')
        self.send('/model gemma')
        self.send('second')
        self.send('/accept')
        self.send('/mode deep')
        with self.assertRaises(Blocked):
            self.send('/follow sample')
        self.send('/new')
        with self.assertRaises(Blocked):
            self.send('/result')
        self.assertEqual(2, self.worker.call_count)

    def test_local_queue_and_resume(self):
        self.assertIn('QUEUED', self.send('/enqueue sample'))
        key = self.v.last[:8]
        self.assertIn(key, self.send('/queue'))
        with self.assertRaises(Blocked):
            self.send('/resume')
        self.worker.assert_not_called()
        self.v.confirm = lambda q: True
        self.assertIn('VERIFYING', self.send('/resume ' + key))
        self.assertIn('sample', self.send('/result ' + key))
        self.assertIn('CANCELLED', self.send('/cancel ' + key))
        self.assertIn('No tasks', self.send('/queue'))

    def test_no_resume_of_external_routes(self):
        self.v.confirm = lambda q: True
        for key in (self.cloud('claude'), self.create(tool=None, shared_ollama=True)):
            with self.assertRaises(Blocked):
                self.send('/resume ' + key)
        self.worker.assert_not_called()

    def test_interrupt_uncertain_cloud_never_replays(self):
        self.worker.side_effect = KeyboardInterrupt
        self.v.confirm = lambda q: True
        self.send('/model claude')
        self.assertIn('RECOVERY_REQUIRED', self.send('unit test'))
        with self.assertRaises(Blocked):
            self.send('/resume')
        self.assertEqual(1, self.worker.call_count)

    def test_refuse_accept_and_cancel(self):
        self.send('synthetic')
        for cmd in ('/accept', '/cancel'):
            with self.assertRaises(Blocked):
                self.send(cmd)
        self.assertEqual('VERIFYING', self.sql('select status from tasks'))

    def test_control_text(self):
        self.assertEqual('ab[2J\nok', vessel.clean('a\u202eb\x1b[2J\r\nok\x07'))
        self.assertIsNone(self.send('/exit'))


class Views(Case):
    def test_catalog(self):
        data = [dict(id='skill:'+s, type='skill', name='svg-art', source=s,
                     fingerprint=fp, metadata={'scripts': s == 'two'})
                for s, fp in [('one', 'a'), ('two', 'a'), ('three', 'b')]]
        result = skill_catalog.lookup(data, 'two svg')
        self.assertEqual(2, result['distinct_documents'])
        self.assertEqual(1, len(result['matches']))
        self.assertEqual(['scripts'], result['matches'][0]['flags'])
        self.assertEqual(2, result['matches'][0]['copies'])
        self.assertTrue(result['inventory_only'])
        with self.assertRaises(Blocked):
            skill_catalog.lookup(data, 'password=synthetic')

    def test_map_scoped_no_import(self):
        src = self.root/'omega'
        src.mkdir()
        (src/'a.py').write_text('raise AssertionError()\n# hidden\ndef hello(x="private"):\n    pass\n')
        (src/'b.py').write_text('def broken')
        (self.root/'c.py').write_text('def other(): pass')
        data = views.code_map(self.root)
        self.assertEqual('omega/a.py  hello@3', data['map'])
        self.assertEqual(1, data['skipped_files'])
        self.assertEqual('', views.code_map(self.root, 'private')['map'])
        self.assertEqual(1, views.code_map(self.root, budget=8)['omitted_symbols'])
        self.assertIn('dispatch@', views.code_map(config.ROOT, 'dispatch')['map'])

    def test_new_commands_and_redirects(self):
        for d in ['omega', 'migrations']:
            shutil.copytree(config.ROOT/d, self.root/d)
        def launch(*args):
            return subprocess.run([sys.executable, '-I', '-B', str(self.root/'omega/__main__.py'), *args],
                                  capture_output=True, text=True, input='', timeout=20)
        for alias in ('vessel', 'chat', 'shell'):
            self.assertIn('VESSEL', launch(alias, '--preview').stdout)
        self.assertIn('interactive_terminal_required', launch('shell').stderr)
        self.assertIn('OMEGA', launch().stdout)
        self.assertIn('providers', json.loads(launch('status', '--json').stdout))
        self.assertIn('dispatch@', json.loads(launch('map', 'dispatch').stdout)['map'])
        self.assertEqual(8, len(json.loads(launch('agents').stdout)))
        self.assertEqual(0, self.sql('select count(*) from tasks'))


@unittest.skipUnless((config.ROOT/'.vessel-lib/prompt_toolkit').exists(), 'optional Vessel editor')
class Editor(Case):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(sys, 'path', [str(config.ROOT/'.vessel-lib'), *sys.path]))
        from omega import vessel_editor
        self.editor = vessel_editor
        self.v = vessel.Session(self.root, self.cfg, self.db)

    def test_editor_keys(self):
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        with create_pipe_input() as pipe:
            ui = self.editor.create_editor(self.v, input=pipe, output=DummyOutput())
            pipe.send_text('/lines alpha\x1b\rbeta\r')
            self.assertEqual('/lines alpha\nbeta', ui.prompt())
            pipe.send_text('\x1b[200~/stats hello\nthere\x1b[201~\r')
            self.assertEqual('/stats hello\nthere', ui.prompt())
            pipe.send_text('\x04')
            with self.assertRaises(EOFError):
                ui.prompt()

    def test_choices_and_history(self):
        from prompt_toolkit.document import Document
        pal = self.editor.Palette(self.v)
        def options(text):
            return [c.text for c in pal.get_completions(Document(text), None)]
        self.assertEqual(['model', 'mode'], options('/mod'))
        self.assertEqual(['qwen3','qwen4'], options('/model qw'))
        self.assertEqual([], options('text'))
        h = self.editor.History()
        h.append_string('password=synthetic')
        self.assertEqual([], h.get_strings())
        for n in range(104):
            h.append_string(str(n))
        self.assertEqual(100, len(h.get_strings()))
