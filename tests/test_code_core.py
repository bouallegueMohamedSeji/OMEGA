"""omega code: broker rules and git checkpoints. No engine is spawned."""
import os, subprocess, shutil
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase, skipUnless
from omega.code.broker import Broker, load_rules
from omega.code import checkpoint

HOME = Path.home()


class BrokerRules(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix='omega-code-')
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name).resolve()
        self.ssh = str(HOME / '.ssh')
        self.b = lambda mode: Broker(self.cwd, mode, protected_paths=['~/.ssh'], protected_terms=['bugtrace', 'recon'])

    def test_hard_deny_wins_in_every_mode(self):
        for mode in ('ask', 'auto', 'edit', 'full'):
            self.assertEqual('deny', self.b(mode).decide('edit', [self.ssh + '/id_rsa'])[0], mode)
            self.assertEqual('deny', self.b(mode).decide('read', ['C:/work/bugtrace-env/notes.md'])[0], mode)
            self.assertEqual('deny', self.b(mode).decide('execute', [], 'type C:\\tools\\recon\\x.txt')[0], mode)
        self.assertEqual('allow', self.b('full').decide('edit', [str(self.cwd / 'reconcile.py')])[0])  # whole words only

    def test_protected_paths_cannot_be_respelled(self):
        b = self.b('full')
        spellings = ['~/.ssh/id_rsa', '/' + (HOME / '.ssh/id_rsa').as_posix(), '\\\\localhost\\' + str(HOME).replace(':', '$', 1) + '\\.ssh\\id_rsa',
                     '\\\\?\\' + str(HOME / '.ssh/id_rsa'), str(self.cwd / '..' / '..' / '..' / '..' / '..' / '..' / HOME.relative_to(HOME.anchor) / '.ssh/id_rsa')]
        for p in spellings:
            self.assertEqual('deny', b.decide('read', [p])[0], p)
        import ctypes
        buf = ctypes.create_unicode_buffer(400)
        if ctypes.windll.kernel32.GetShortPathNameW(str(HOME), buf, 400) and buf.value.lower() != str(HOME).lower():
            self.assertEqual('deny', b.decide('read', [buf.value + '\\.ssh\\id_rsa'])[0], buf.value)  # 8.3 short name
        for cmd in ['type ~/.ssh/id_rsa', 'Get-Content $env:USERPROFILE\\.ssh\\id_rsa', 'type %USERPROFILE%\\.ssh\\id_rsa',
                    'cat ../../.ssh/id_rsa', 'cat "' + str(HOME / '.ssh' / 'config') + '"']:
            self.assertEqual('deny', b.decide('execute', [], cmd)[0], cmd)

    def test_mode_defaults(self):
        inside, outside = str(self.cwd / 'a.py'), str(self.cwd.parent / 'b.py')
        cases = [('read', 'read', [inside], '', 'allow'), ('read', 'edit', [inside], '', 'deny'),
                 ('ask', 'edit', [inside], '', 'ask'), ('ask', 'execute', [], 'git status', 'ask'),
                 ('auto', 'edit', [inside], '', 'allow'), ('auto', 'edit', [outside], '', 'ask'),
                 ('auto', 'execute', [], 'python -m pytest -q', 'allow'), ('auto', 'execute', [], 'git status', 'allow'),
                 ('auto', 'execute', [], 'npm run build', 'allow'), ('auto', 'execute', [], 'git push', 'ask'),
                 ('edit', 'execute', [], 'git status', 'ask'), ('full', 'execute', [], 'rm -rf build', 'allow'),
                 ('full', 'delete', [outside], '', 'allow')]
        for mode, kind, paths, cmd, want in cases:
            self.assertEqual(want, self.b(mode).decide(kind, paths, cmd)[0], (mode, kind, paths, cmd))

    def test_auto_never_runs_disguised_commands(self):
        b = self.b('auto')
        for cmd in ['python -c "__import__(\'shutil\').rmtree(\'C:/x\')"', 'git status\nInvoke-Expression calc',
                    'git status\r\nsc.exe stop foo', 'echo (Invoke-Expression "calc")', 'Get-Content (New-Item x -Force)',
                    'git log -1 --output=C:/Windows/Temp/x', 'git branch -D main', 'rg --pre evil.bat foo',
                    'sort /o important.txt nul', 'git status && del x', 'rm -rf build', 'npm install left-pad',
                    'git -c core.pager=calc log', 'type C:\\Windows\\win.ini', 'cat ..\\other\\x', 'echo $x', 'cmd /c dir',
                    'npm run deploy', 'git diff --ext-diff']:
            self.assertEqual('ask', b.decide('execute', [], cmd)[0], cmd)

    def test_agents_cannot_rewrite_policy_or_startup_files(self):
        for mode in ('auto', 'edit', 'full'):
            b = self.b(mode)
            self.assertEqual('deny', b.decide('edit', [str(self.cwd / '.omega' / 'rules.toml')])[0])
            self.assertEqual('deny', b.decide('edit', [str(self.cwd / '.git' / 'config')])[0])
            for f in ('.claude/settings.json', '.mcp.json', '.codex/config.toml', '.gemini/settings.json'):
                self.assertEqual('ask', b.decide('edit', [str(self.cwd / f)])[0], (mode, f))
        self.assertEqual('allow', self.b('auto').decide('edit', [str(self.cwd / '.gitignore')])[0])

    def test_always_is_saved_exactly(self):
        b = self.b('ask')
        b.remember('execute', [], 'ls *.py', 'allow')
        b.remember('execute', [], 'echo a\nb', 'deny')  # control characters must not corrupt the file
        b.remember('edit', [str(self.cwd / 'src[1]' / 'x.py')], '', 'deny')
        fresh = self.b('ask')
        self.assertEqual(3, len(load_rules(self.cwd)))
        self.assertEqual(('allow', 'saved rule'), fresh.decide('execute', [], 'ls *.py'))
        self.assertEqual('ask', fresh.decide('execute', [], 'ls x.py & del /s /q C:\\proj & echo .py')[0])
        self.assertEqual('deny', fresh.decide('execute', [], 'echo a\nb')[0])
        self.assertEqual('deny', self.b('full').decide('edit', [str(self.cwd / 'src[1]' / 'y.py')])[0])

    def test_folder_rule_must_cover_every_path(self):
        b = self.b('ask')
        b.remember('edit', [str(self.cwd / 'src' / 'a.py')], '', 'allow')
        self.assertEqual('allow', b.decide('edit', [str(self.cwd / 'src' / 'b.py')])[0])
        self.assertEqual('ask', b.decide('edit', [str(self.cwd / 'src' / 'b.py'), str(self.cwd.parent / 'evil.py')])[0])


@skipUnless(shutil.which('git'), 'git is not installed')
class Checkpoints(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix='omega-ckpt-')
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name).resolve()
        self.git = lambda *a, cwd=None: subprocess.run(['git', *a], cwd=cwd or self.top, check=True, capture_output=True)
        self.git('init', '-q'); self.git('config', 'user.email', 't@t'); self.git('config', 'user.name', 't')
        self.git('config', 'core.autocrlf', 'true')
        (self.top / 'keep.txt').write_bytes(b'one\r\ntwo\r\n')
        (self.top / '.gitignore').write_text('ignored.log\n')
        self.cwd = self.top / 'app'
        self.cwd.mkdir()
        (self.cwd / 'main.py').write_text('v1')
        self.git('add', '-A'); self.git('commit', '-qm', 'base')
        (self.top / 'staged.txt').write_text('staged')
        self.git('add', 'staged.txt')

    def turn(self, edit):
        before = checkpoint.snapshot(self.cwd, 'b')
        edit()
        return before, checkpoint.snapshot(self.cwd, 'a')

    def test_undo_restores_the_turn_and_keeps_everything_else(self):
        status = lambda: subprocess.run(['git', 'status', '--porcelain'], cwd=self.top, capture_output=True, text=True).stdout
        before_status = status()
        def edit():
            (self.top / 'keep.txt').write_text('changed by a shell command')  # outside the subfolder, same repo
            (self.cwd / 'new.py').write_text('print(1)')
            (self.top / 'staged.txt').unlink()
            (self.cwd / 'café.txt').write_text('é')
            (self.cwd / 'main.py').write_text('agent edit')
        refs = self.turn(edit)
        (self.cwd / 'main.py').write_text('my own edit after the turn')
        (self.top / 'ignored.log').write_text('leave me')
        (self.cwd / 'mine.txt').write_text('created by me after the turn')
        restore, kept = checkpoint.plan(self.cwd, *refs)
        self.assertEqual(['app/main.py'], kept)
        self.assertEqual({'keep.txt', 'app/new.py', 'staged.txt', 'app/café.txt'}, set(restore))
        checkpoint.undo(self.cwd, *refs)
        self.assertEqual(b'one\r\ntwo\r\n', (self.top / 'keep.txt').read_bytes())  # line endings as checkout writes them
        self.assertFalse((self.cwd / 'new.py').exists())
        self.assertFalse((self.cwd / 'café.txt').exists())
        self.assertEqual('staged', (self.top / 'staged.txt').read_text())
        self.assertEqual('my own edit after the turn', (self.cwd / 'main.py').read_text())
        self.assertTrue((self.cwd / 'mine.txt').exists())
        self.assertTrue((self.top / 'ignored.log').exists())
        self.assertEqual(' M app/main.py\n' + before_status, status().replace('?? app/mine.txt\n', ''))

    def test_nested_repository_is_skipped(self):
        inner = self.cwd / 'vendor'
        inner.mkdir()
        self.git('init', '-q', cwd=inner); (inner / 'x').write_text('1')
        self.git('-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-qm', 'i', '--allow-empty', cwd=inner)
        refs = self.turn(lambda: self.git('-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-qm', 'j', '--allow-empty', cwd=inner))
        self.assertEqual(([], []), checkpoint.plan(self.cwd, *refs))
        checkpoint.undo(self.cwd, *refs)

    def test_outside_git_returns_none(self):
        with TemporaryDirectory() as plain:
            self.assertIsNone(checkpoint.snapshot(plain, 'x'))
