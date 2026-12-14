"""omega code conductor over scripted engines. Frames follow the real transcripts captured on 14 Dec 2026."""
import json, queue
from pathlib import Path
from tests import Case, patch
from omega.code import engines
from omega.code.session import Conductor
from omega.code.events import Text, Approval, Notice, TurnEnd, ToolCall, Usage
from omega.types import Blocked


class FakeProc:
    """Replays frames; a callable in the script waits until it returns True for the frames sent so far."""
    def __init__(self, script):
        self.script, self.sent, self.closed = list(script), [], False

    def send(self, data):
        self.sent.append(json.loads(data))

    def line(self, timeout=None):
        if not self.script:
            raise queue.Empty
        item = self.script[0]
        if callable(item):
            try:
                ready = item(self.sent)
            except KeyboardInterrupt:
                self.script.pop(0)  # one Ctrl+C per script entry
                raise
            if not ready:
                raise queue.Empty
            self.script.pop(0)
            return self.line(timeout)
        self.script.pop(0)
        return item if isinstance(item, bytes) else json.dumps(item).encode()

    def alive(self):
        return not self.closed

    def close(self):
        self.closed = True


def answered(request_id):
    return lambda sent: any(s.get('type') == 'control_response' and s['response']['request_id'] == request_id for s in sent)


def answered_interrupt(sent):
    return any(s.get('request', {}).get('subtype') == 'interrupt' for s in sent)


def claude_write(path, text='Done.'):
    return [
        {'type': 'control_response', 'response': {'subtype': 'success', 'request_id': 'omega_init', 'response': {}}},
        {'type': 'system', 'subtype': 'init', 'session_id': 'sess-1'},
        {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 'toolu_1', 'name': 'Write',
                                                       'input': {'file_path': path, 'content': 'hi'}}]}, 'session_id': 'sess-1'},
        {'type': 'control_request', 'request_id': 'req-1', 'request': {'subtype': 'can_use_tool', 'tool_name': 'Write',
                                                                       'input': {'file_path': path, 'content': 'hi'}, 'description': 'hello.txt'}},
        answered('req-1'),
        {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_1', 'content': 'File created'}]}},
        {'type': 'stream_event', 'event': {'delta': {'type': 'text_delta', 'text': text}}},
        {'type': 'rate_limit_event', 'rate_limit_info': {'utilization': 0.97, 'resetsAt': 1797270600}},
        {'type': 'result', 'is_error': False, 'session_id': 'sess-1', 'total_cost_usd': 0.44,
         'usage': {'input_tokens': 6, 'cache_read_input_tokens': 100, 'output_tokens': 40}},
    ]


class Harness(Case):
    def setUp(self):
        super().setUp()
        self.work = self.root / 'project'
        self.work.mkdir()
        self.enterContext(patch('omega.code.engines.executable', return_value='C:/fake/engine.exe'))
        self.procs = []

    def conductor(self, scripts, mode='ask', engine='claude', trust=True):
        scripts = list(scripts)
        def spawn(args, cwd, env):
            p = FakeProc(scripts.pop(0))
            p.args = args
            self.procs.append(p)
            return p
        c = Conductor(self.root, self.cfg, self.db, self.work, engine=engine, mode=mode, spawn=spawn)
        if trust:
            c.trust()
        self.addCleanup(c.close)
        return c

    def drive(self, c, text, choose=None):
        events, gen = [], c.run(text)
        for ev in gen:
            events.append(ev)
            if isinstance(ev, Approval):
                c.reply(ev, choose(ev) if choose else 'once')
        return events

class Conduct(Harness):
    def test_ask_mode_surfaces_approval_and_streams(self):
        c = self.conductor([claude_write(str(self.work / 'hello.txt'))])
        events = self.drive(c, 'create hello.txt')
        kinds = [type(e).__name__ for e in events]
        self.assertIn('Approval', kinds)
        self.assertEqual('Done.', ''.join(e.delta for e in events if isinstance(e, Text)))
        self.assertEqual(TurnEnd('done'), events[-1])
        resp = [s for s in self.procs[0].sent if s.get('type') == 'control_response'][0]['response']['response']
        self.assertEqual('allow', resp['behavior'])
        self.assertEqual(0.97, c.quota['claude'].used)
        args = self.procs[0].args
        self.assertIn('manual', args)
        self.assertTrue(any('.ssh' in a for a in args))  # hard-deny paths also go to Claude's own deny rules
        row = self.db.execute('SELECT status,tool_calls,approvals,input_tokens FROM code_turns').fetchone()
        self.assertEqual(('done', 1, 1, 106), tuple(row))

    def test_auto_mode_approves_edits_inside_folder_without_asking(self):
        c = self.conductor([claude_write(str(self.work / 'hello.txt'))], mode='auto')
        events = self.drive(c, 'create hello.txt', choose=lambda ev: self.fail('should not ask'))
        self.assertNotIn('Approval', [type(e).__name__ for e in events])

    def test_reject_always_is_remembered(self):
        c = self.conductor([claude_write(str(self.work / 'hello.txt'))])
        self.drive(c, 'create hello.txt', choose=lambda ev: 'reject_always')
        resp = [s for s in self.procs[0].sent if s.get('type') == 'control_response'][0]['response']['response']
        self.assertEqual('deny', resp['behavior'])
        self.assertEqual('deny', c.broker.decide('edit', [str(self.work / 'other.txt')])[0])

    def test_protected_path_stops_the_turn_even_in_full_mode(self):
        secret = str(Path.home() / '.ssh' / 'id_rsa')
        script = claude_write(secret)
        script[2]['message']['content'][0]['name'] = 'Read'  # reads never ask Claude's host: only the backstop sees them
        script[3:5] = []
        c = self.conductor([script], mode='full')
        events = self.drive(c, 'read my key')
        self.assertIn(Notice('protected_action_stopped', f'Read (protected folder)'), events)
        self.assertTrue(any(s.get('request', {}).get('subtype') == 'interrupt' for s in self.procs[0].sent))

    def test_quota_failure_switches_engine_with_handoff(self):
        codex = [{'id': 1, 'result': {}}, {'id': 2, 'result': {'thread': {'id': 'thr-1'}}},
                 {'id': 3, 'result': {'turn': {'id': 'turn-1'}}},
                 {'method': 'error', 'params': {'error': {'message': 'You have hit your usage limit', 'codexErrorInfo': 'usageLimitExceeded'}}},
                 {'method': 'turn/completed', 'params': {'turn': {'status': 'failed'}}}]
        acp = [{'jsonrpc': '2.0', 'id': 1, 'result': {'protocolVersion': 1}},
               {'jsonrpc': '2.0', 'id': 2, 'result': {'sessionId': 'acp-1'}},
               {'jsonrpc': '2.0', 'id': 3, 'result': {}},
               {'jsonrpc': '2.0', 'method': 'session/update', 'params': {'update': {'sessionUpdate': 'agent_message_chunk', 'content': {'text': 'ok'}}}},
               {'jsonrpc': '2.0', 'id': 4, 'result': {'stopReason': 'end_turn'}}]
        self.cfg['omega']['code']['order'] = ['codex', 'agy']
        c = self.conductor([codex, acp], engine='auto')
        first = self.drive(c, 'build it')
        self.assertEqual(TurnEnd('failed', 'QUOTA_EXHAUSTED'), first[-1])
        self.assertEqual('QUOTA_EXHAUSTED', self.sql("SELECT state FROM provider_health WHERE provider_id='codex'"))
        second = self.drive(c, 'continue')
        self.assertEqual(TurnEnd('done'), second[-1])
        prompt = [s for s in self.procs[1].sent if s.get('method') == 'session/prompt'][0]['params']['prompt'][0]['text']
        self.assertIn('Omega handoff', prompt)
        self.assertIn('User: build it', prompt)

    def test_acp_permission_options_and_loop_guard(self):
        perm = lambda i: {'jsonrpc': '2.0', 'id': f'p{i}', 'method': 'session/request_permission',
                          'params': {'toolCall': {'name': 'run_command', 'args': {'CommandLine': 'cmd /c dir'}},
                                     'options': [{'kind': 'allow_once', 'optionId': 'allow'}, {'kind': 'reject_once', 'optionId': 'deny'}]}}
        call = lambda i: {'jsonrpc': '2.0', 'method': 'session/update', 'params': {'update': {
            'sessionUpdate': 'tool_call', 'toolCallId': f'c{i}', 'name': 'run_command', 'args': {'CommandLine': 'cmd /c dir'}}}}
        acp = [{'jsonrpc': '2.0', 'id': 1, 'result': {}}, {'jsonrpc': '2.0', 'id': 2, 'result': {'sessionId': 's'}},
               {'jsonrpc': '2.0', 'id': 3, 'result': {}}, call(1), perm(1), call(2), call(3),
               {'jsonrpc': '2.0', 'id': 4, 'result': {'stopReason': 'cancelled'}}]
        c = self.conductor([acp], engine='agy')
        events = self.drive(c, 'list', choose=lambda ev: 'reject')
        sent = self.procs[0].sent
        self.assertIn({'jsonrpc': '2.0', 'id': 'p1', 'result': {'outcome': {'outcome': 'selected', 'optionId': 'deny'}}}, sent)
        self.assertIn(Notice('loop_stopped', 'run_command'), events)
        self.assertTrue(any(s.get('method') == 'session/cancel' for s in sent))
        self.assertEqual(TurnEnd('interrupted', 'cancelled'), events[-1])

    def test_malformed_and_silent_streams_end_cleanly(self):
        script = [{'type': 'system', 'subtype': 'init', 'session_id': 's'}, b'{not json']
        c = self.conductor([script])
        with patch('omega.code.engines.IDLE_SECONDS', 0.05):
            events = self.drive(c, 'hello')
        self.assertIn(Notice('engine_protocol_error'), events)
        self.assertEqual(TurnEnd('limit', 'engine_silent'), events[-1])
        self.assertEqual('limit', self.sql('SELECT status FROM code_turns'))

    def test_trust_gate_and_protected_folder(self):
        (self.work / '.mcp.json').write_text('{}')
        c = self.conductor([[]], trust=False)
        self.assertEqual(['.mcp.json'], c.warnings())
        with self.assertRaisesRegex(Blocked, 'folder_not_trusted'):
            next(c.run('hi'))
        bad = self.root / 'red-team-lab'
        bad.mkdir()
        with self.assertRaisesRegex(Blocked, 'protected_folder'):
            Conductor(self.root, self.cfg, self.db, bad, engine='claude').trust()


class Terminal(Harness):
    def test_screen_runs_a_turn_and_answers_approvals(self):
        from omega.code.tui import Screen
        c = self.conductor([claude_write(str(self.work / 'hello.txt'), 'All set.')])
        printed, asked = [], []
        screen = Screen(c, out=lambda *a, **k: printed.append(''.join(map(str, a))),
                        ask=lambda prompt, allowed: asked.append(prompt) or 'a')
        self.assertTrue(screen.handle('make hello.txt'))
        self.assertEqual(1, len(asked))
        self.assertIn('All set.', ''.join(printed))
        self.assertEqual('allow', c.broker.decide('edit', [str(self.work / 'again.txt')])[0])  # "always" saved a rule
        self.assertTrue(screen.handle('/mode auto'))
        self.assertEqual('auto', c.mode)
        self.assertTrue(screen.handle('/mode nope'))
        self.assertIn('Modes:', printed[-1])
        self.assertFalse(screen.handle('/quit'))

    def test_bare_omega_opens_code(self):
        from omega import cli
        args = cli.parser(self.cfg).parse_args(['code', 'fix the tests', '--mode', 'auto', '--engine', 'agy'])
        self.assertEqual(('code', 'fix the tests', 'auto', 'agy'), (args.cmd, args.prompt, args.mode, args.engine))


class Gemini(Harness):
    def test_agy_in_ask_mode_warns_and_flags_unasked_edits(self):
        write = {'jsonrpc': '2.0', 'method': 'session/update', 'params': {'update': {
            'sessionUpdate': 'tool_call', 'toolCallId': 'w1', 'name': 'write_file', 'kind': 'edit',
            'locations': [{'path': str(self.work / 'a.txt')}], 'args': {'TargetFile': str(self.work / 'a.txt')}}}}
        done = {'jsonrpc': '2.0', 'method': 'session/update', 'params': {'update': {
            'sessionUpdate': 'tool_call_update', 'toolCallId': 'w1', 'status': 'completed',
            'content': [{'type': 'diff', 'path': '/' + (self.work / 'a.txt').as_posix(), 'oldText': '', 'newText': 'hi'}]}}}
        acp = [{'jsonrpc': '2.0', 'id': 1, 'result': {}}, {'jsonrpc': '2.0', 'id': 2, 'result': {'sessionId': 's'}},
               {'jsonrpc': '2.0', 'id': 3, 'result': {}}, write, done, {'jsonrpc': '2.0', 'id': 4, 'result': {'stopReason': 'end_turn'}}]
        events = self.drive(self.conductor([acp], engine='agy'), 'write a.txt')
        self.assertEqual(Notice('engine_edits_without_asking', 'agy'), events[0])
        self.assertIn(Notice('acted_without_asking', 'agy: write_file'), events)
        call = [e for e in events if isinstance(e, ToolCall)][0]
        self.assertEqual((str(self.work / 'a.txt'),), call.paths)  # locations and args name one file once
        diff = [e for e in events if type(e).__name__ == 'Diff'][0]
        self.assertEqual((self.work / 'a.txt').as_posix(), diff.path)


class ReviewFixes(Harness):
    def acp(self, *frames, end='end_turn'):
        return [{'jsonrpc': '2.0', 'id': 1, 'result': {}}, {'jsonrpc': '2.0', 'id': 2, 'result': {'sessionId': 's'}},
                {'jsonrpc': '2.0', 'id': 3, 'result': {}}, *frames, {'jsonrpc': '2.0', 'id': 4, 'result': {'stopReason': end}}]

    def test_ctrl_c_stops_then_drains_so_the_next_turn_is_clean(self):
        def ctrl_c(sent):
            raise KeyboardInterrupt
        script = claude_write(str(self.work / 'a.txt'))[:3] + [ctrl_c, answered_interrupt,
                 {'type': 'stream_event', 'event': {'delta': {'type': 'text_delta', 'text': 'late words'}}},
                 {'type': 'result', 'is_error': False, 'terminal_reason': 'interrupted', 'session_id': 'sess-1', 'usage': {}},
                 {'type': 'stream_event', 'event': {'delta': {'type': 'text_delta', 'text': 'second answer'}}},
                 {'type': 'result', 'is_error': False, 'session_id': 'sess-1', 'usage': {}}]
        c = self.conductor([script])
        first = self.drive(c, 'one')
        self.assertIn(Notice('stopping'), first)
        self.assertEqual(TurnEnd('interrupted'), first[-1])
        self.assertIn('late words', ''.join(e.delta for e in first if isinstance(e, Text)))
        second = self.drive(c, 'two')
        self.assertEqual('second answer', ''.join(e.delta for e in second if isinstance(e, Text)))
        self.assertEqual([('interrupted',), ('done',)], [tuple(r) for r in self.db.execute('SELECT status FROM code_turns ORDER BY seq')])

    def test_second_ctrl_c_abandons_and_the_engine_resumes(self):
        def ctrl_c(sent):
            raise KeyboardInterrupt
        first = claude_write(str(self.work / 'a.txt'))[:3] + [ctrl_c, ctrl_c, {'type': 'result', 'session_id': 'sess-1'}]
        second = [{'type': 'stream_event', 'event': {'delta': {'type': 'text_delta', 'text': 'fresh'}}},
                  {'type': 'result', 'is_error': False, 'session_id': 'sess-1', 'usage': {}}]
        c = self.conductor([first, second])
        self.assertEqual(TurnEnd('interrupted', 'abandoned'), self.drive(c, 'one')[-1])
        self.assertTrue(self.procs[0].closed)
        self.assertEqual(TurnEnd('done'), self.drive(c, 'two')[-1])
        self.assertEqual('sess-1', self.procs[1].args[self.procs[1].args.index('--resume') + 1])

    def test_loop_guard_compares_full_tool_input(self):
        grep = lambda i, pattern: {'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': f't{i}', 'name': 'Grep', 'input': {'pattern': pattern, 'path': str(self.work)}}]}}
        script = [grep(1, 'a'), grep(2, 'b'), grep(3, 'c'), {'type': 'result', 'is_error': False, 'usage': {}}]
        events = self.drive(self.conductor([script]), 'search')
        self.assertFalse([e for e in events if isinstance(e, Notice) and e.code == 'loop_stopped'])

    def test_protected_approval_is_refused_and_stops_the_turn(self):
        script = claude_write(str(Path.home() / '.ssh' / 'config'))
        events = self.drive(self.conductor([script], mode='full'), 'edit ssh config', choose=lambda ev: self.fail('asked'))
        resp = [s for s in self.procs[0].sent if s.get('type') == 'control_response'][0]['response']['response']
        self.assertEqual('deny', resp['behavior'])
        self.assertTrue(any(s.get('request', {}).get('subtype') == 'interrupt' for s in self.procs[0].sent))

    def test_codex_error_shapes_and_login_failures(self):
        start = [{'id': 1, 'result': {}}, {'id': 2, 'result': {'thread': {'id': 'thr'}}}, {'id': 3, 'result': {'turn': {'id': 't'}}}]
        codex = start + [{'method': 'error', 'params': {'error': {'message': 'x', 'codexErrorInfo': {'httpConnectionFailed': {'status': 502}}}}},
                         {'method': 'turn/completed', 'params': {'turn': {'status': 'failed'}}}]
        self.assertEqual('failed', self.drive(self.conductor([codex], engine='codex'), 'go')[-1].status)
        claude = [{'type': 'result', 'is_error': True, 'api_error': 'no_credential', 'session_id': 's', 'usage': {}}]
        self.drive(self.conductor([claude]), 'go')
        self.assertEqual('AUTH_REQUIRED', self.sql("SELECT state FROM provider_health WHERE provider_id='claude'"))

    def test_changed_startup_file_needs_trust_again(self):
        import os, time
        c = self.conductor([claude_write(str(self.work / 'a.txt'))])
        self.assertTrue(c.trusted())
        hook = self.work / '.mcp.json'
        hook.write_text('{}')
        future = time.time() + 5
        os.utime(hook, (future, future))
        self.assertFalse(c.trusted())
        from omega.code.tui import Screen
        printed = []
        screen = Screen(c, out=lambda *a, **k: printed.append(''.join(map(str, a))), ask=lambda p, allowed: 'n')
        screen.handle('hello')
        self.assertFalse(self.procs)  # refused: no engine started
        self.assertTrue(any('changed since you trusted' in line for line in printed))

    def test_resume_needs_a_real_prefix(self):
        c = self.conductor([[]])
        for bad in ('', '%', 'ab', 'a_b%'):
            with self.assertRaises(Blocked):
                c.resume(bad)


class Improvements(Harness):
    def screen(self, c, answer='y'):
        from omega.code.tui import Screen
        printed = []
        return Screen(c, out=lambda *a, **k: printed.append(''.join(map(str, a))), ask=lambda p, allowed: answer), printed

    def test_approval_shows_the_proposed_edit(self):
        script = claude_write(str(self.work / 'a.py'))
        script[3]['request'].update(tool_name='Edit', input={'file_path': str(self.work / 'a.py'), 'old_string': 'x = 1', 'new_string': 'x = 2'})
        c = self.conductor([script])
        screen, printed = self.screen(c)
        screen.handle('change x')
        text = '\n'.join(printed)
        self.assertIn('-x = 1', text)
        self.assertIn('+x = 2', text)

    def test_codex_approval_carries_the_item_diff_and_mcp_is_off(self):
        start = [{'id': 1, 'result': {}}, {'id': 2, 'result': {'thread': {'id': 'thr'}}}, {'id': 3, 'result': {'turn': {'id': 't'}}}]
        item = {'type': 'fileChange', 'id': 'i1', 'changes': [{'path': str(self.work / 'b.py'), 'kind': {'type': 'add'}, 'diff': '+print(1)'}]}
        codex = start + [{'method': 'item/started', 'params': {'item': item}},
                         {'id': 'r1', 'method': 'item/fileChange/requestApproval', 'params': {'itemId': 'i1'}},
                         lambda sent: any(s.get('id') == 'r1' and 'result' in s for s in sent),
                         {'method': 'turn/completed', 'params': {'turn': {'status': 'completed'}}}]
        seen = []
        self.drive(self.conductor([codex], engine='codex'), 'add b.py', choose=lambda ev: seen.append(ev) or 'once')
        self.assertEqual('+print(1)', seen[0].preview)
        self.assertEqual((str(self.work / 'b.py'),), seen[0].paths)
        config = [s for s in self.procs[0].sent if s.get('method') == 'thread/start'][0]['params']['config']
        self.assertEqual({'plugins': False, 'apps': False}, config['features'])

    def test_claude_ignores_outside_mcp_servers(self):
        c = self.conductor([claude_write(str(self.work / 'a.txt'))])
        self.drive(c, 'x')
        self.assertIn('--strict-mcp-config', self.procs[0].args)

    def test_markdown_renders_per_line(self):
        from omega.code.tui import Markdown, BOLD, CYAN
        lines = []
        md = Markdown(lines.append)
        md.feed('# Title\n- item with `code`\n```py\nx = 1\n```\nsee [a.py](file:///C:/p/a.py) and **this**')
        md.flush()
        self.assertEqual(BOLD + 'Title', lines[0][:len(BOLD) + 5])
        self.assertIn('• item with ' + CYAN + 'code', lines[1])
        self.assertIn('x = 1', lines[3])
        self.assertTrue(md.fence is False)
        self.assertIn('see a.py and ' + BOLD + 'this', lines[-1])

    def test_footer_counts_changed_files(self):
        import subprocess
        subprocess.run(['git', 'init', '-q'], cwd=self.work, check=True)
        script = claude_write(str(self.work / 'a.txt'))
        script.insert(5, lambda sent: (self.work / 'a.txt').write_text('one\ntwo\n') or True)
        c = self.conductor([script])
        screen, printed = self.screen(c)
        screen.handle('write a.txt')
        self.assertEqual((1, 2, 0), c.summary['files'])
        self.assertTrue(any('1 file changed' in line for line in printed))

    def test_bang_runs_and_shares_output_next_turn(self):
        c = self.conductor([claude_write(str(self.work / 'a.txt'))])
        screen, printed = self.screen(c)
        screen.handle('!Write-Output omega-bang-check')
        self.assertTrue(any('omega-bang-check' in line for line in printed))
        self.drive(c, 'what did I run?')
        user = [s for s in self.procs[0].sent if s.get('type') == 'user'][0]['message']['content']
        self.assertIn('omega-bang-check', user)
        self.assertEqual([], c.notes)

    def test_shift_tab_cycles_and_slash_completes(self):
        from omega.code.tui import completions
        c = self.conductor([[]])
        screen, _ = self.screen(c)
        seen = []
        for _ in range(4):
            screen.cycle()
            seen.append(c.mode)
        self.assertEqual(['auto', 'edit', 'read', 'ask'], seen)
        self.assertEqual(['/undo'], completions('/un'))
        self.assertEqual(['auto'], completions('/mode au'))
        self.assertEqual([], completions('hello'))

    def test_continue_resumes_the_latest_session(self):
        c = self.conductor([claude_write(str(self.work / 'a.txt')), []])
        self.drive(c, 'first')
        sid = c.id
        c.new()
        self.assertEqual(sid, c.latest())
        from omega import cli
        self.assertTrue(cli.parser(self.cfg).parse_args(['code', '-c']).resume)
