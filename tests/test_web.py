"""The browser window's server. Synthetic requests only; worker calls are simulated."""
import http.client
import threading
import time
from tests import Case, patch, json, Path
from tests.test_scheduler import D
from omega import web


class Server(Case):
    def setUp(self):
        super().setUp()
        self.enterContext(patch('omega.resources.telemetry', return_value=D))
        self.pretend_local_installed()
        self.worker = self.enterContext(patch('omega.controller.win.managed', return_value=(0, 'OMEGA_FINAL: sample', '', None)))
        self.server, self.app, url = web.serve(self.root, self.cfg)
        self.port = self.server.server_address[1]
        self.host = f'127.0.0.1:{self.port}'
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .05}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.cookie = f'omega_token={self.app.token}'

    def call(self, method, path, body=None, cookie=True, host=None, origin=True):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'Host': host or self.host}
        if cookie: headers['Cookie'] = self.cookie
        if origin: headers['Origin'] = 'http://' + self.host
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        c.request(method, path, data, headers)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try: payload = json.loads(raw)
        except ValueError: payload = raw
        return r.status, payload, r

    def wait(self, key):
        for _ in range(200):
            t = self.call('GET', f'/api/task/{key}')[1]
            if not t['running']: return t
            time.sleep(.05)
        self.fail('worker did not finish')


class Web(Server):

    def test_token_cookie_host_and_origin_required(self):
        self.assertEqual(403, self.call('GET', '/api/status', cookie=False)[0])
        self.assertEqual(403, self.call('GET', '/api/status', host='evil.example:80')[0])  # DNS rebinding
        self.assertEqual(403, self.call('POST', '/api/plan', {'route': 'stats', 'mode': 'balanced', 'text': 'a'}, origin=False)[0])
        self.assertEqual(403, self.call('GET', '/?t=wrong', cookie=False)[0])
        status, _, r = self.call('GET', '/?t=' + self.app.token, cookie=False)
        self.assertEqual(303, status)
        self.assertIn('HttpOnly; SameSite=Strict', r.getheader('Set-Cookie'))
        status, page, r = self.call('GET', '/')
        self.assertEqual(200, status)
        self.assertIn("default-src 'self'", r.getheader('Content-Security-Policy'))

    def test_page_has_required_landmarks(self):
        page = self.call('GET', '/')[1].decode()
        for needle in ('role="log"', 'aria-live="polite"', 'role="status"', '<dialog', 'lang="en"', 'Skip to request'):
            self.assertIn(needle, page)
        self.assertNotIn('<script>', page)  # CSP forbids inline script
        self.assertIn('textContent', self.call('GET', '/app.js')[1].decode())
        self.assertNotIn('innerHTML', self.call('GET', '/app.js')[1].decode())

    def test_tool_round_trip(self):
        plan = self.call('POST', '/api/plan', {'route': 'stats', 'mode': 'balanced', 'text': 'alpha beta'})[1]
        self.assertIsNone(plan['blocked'])
        key = self.call('POST', '/api/send', {'route': 'stats', 'mode': 'balanced', 'text': 'alpha beta'})[1]['id']
        t = self.wait(key)
        self.assertEqual('COMPLETED', t['status'])
        self.assertEqual('alpha beta', t['title'])
        self.assertIn('words', self.call('GET', f'/api/task/{key}/result')[1]['output'])
        self.assertEqual('alpha beta', self.call('GET', '/api/board')[1][0]['title'])

    def test_cloud_needs_explicit_approval(self):
        body = {'route': 'claude', 'mode': 'balanced', 'text': 'public question'}
        with patch('omega.diagnostics.discovery.executable', return_value='C:/fixture/claude.exe'):
            plan = self.call('POST', '/api/plan', body)[1]
        self.assertTrue(plan['cloud'])
        self.assertIn('public question', plan['payload'])
        for approved in (None, 'true', 1, True):  # a bare flag is never enough
            status, err, _ = self.call('POST', '/api/send', {**body, 'approved': approved})
            self.assertEqual((400, 'cloud_send_declined'), (status, err['code']))
        status, err, _ = self.call('POST', '/api/send', {**body, 'text': 'changed after review', 'approved': True, 'approval': plan['approval']})
        self.assertEqual('cloud_send_declined', err['code'])  # code is for the reviewed text, and is now spent
        with patch('omega.diagnostics.discovery.executable', return_value='C:/fixture/claude.exe'):
            fresh = self.call('POST', '/api/plan', body)[1]['approval']
        self.assertEqual('cloud_send_declined', self.call('POST', '/api/send', {**body, 'approval': fresh})[1]['code'])  # no tick
        with patch('omega.diagnostics.discovery.executable', return_value='C:/fixture/claude.exe'):
            stale, good = (self.call('POST', '/api/plan', body)[1]['approval'] for _ in range(2))
        self.app.approvals[stale] = (self.app.approvals[stale][0], 0)
        self.assertEqual('cloud_send_declined', self.call('POST', '/api/send', {**body, 'approved': True, 'approval': stale})[1]['code'])
        self.assertEqual(0, self.sql('SELECT count(*) FROM tasks'))
        with patch('omega.controller.base.build', return_value=(['x'], '')):
            res = self.call('POST', '/api/send', {**body, 'approved': True, 'approval': good})[1]  # reviewed and ticked
            self.assertIn('id', res, res)
            key = res['id']
            self.wait(key)
        self.assertEqual(1, self.sql('SELECT count(*) FROM tasks'))
        self.assertEqual('cloud_disabled_in_this_mode', self.call('POST', '/api/plan', {**body, 'mode': 'private'})[1]['blocked']['code'])

    def test_accept_requires_opened_result(self):
        self.worker.return_value = (0, '{"type":"result","result":"forty two"}', '', None)
        key = self.cloud('claude')
        with patch('omega.controller.base.build', return_value=(['x'], '')):
            self.assertEqual('VERIFYING', self.dispatch(key, ('claude',)))
        status, err, _ = self.call('POST', f'/api/task/{key}/accept', {})
        self.assertEqual('open_this_answer_before_accepting', err['code'])
        self.assertEqual('forty two', self.call('GET', f'/api/task/{key}/result')[1]['output'])
        self.assertEqual('COMPLETED', self.call('POST', f'/api/task/{key}/accept', {})[1]['status'])

    def test_one_worker_at_a_time(self):
        gate = threading.Event()
        def slow(*a, **k):
            gate.wait(5)
            return (0, 'OMEGA_FINAL: sample', '', None)
        self.worker.side_effect = slow
        first = self.call('POST', '/api/send', {'route': 'gemma', 'mode': 'private', 'text': 'one'})
        self.assertEqual(200, first[0])
        status, err, _ = self.call('POST', '/api/send', {'route': 'gemma', 'mode': 'private', 'text': 'two'})
        self.assertEqual((409, 'worker_busy'), (status, err['code']))
        self.assertEqual(1, self.sql('SELECT count(*) FROM tasks'))
        gate.set()
        self.wait(first[1]['id'])

    def test_local_budget_refused_before_task(self):
        plan = self.call('POST', '/api/plan', {'route': 'qwen3', 'mode': 'private', 'text': 'a' * 12000})[1]
        self.assertEqual('local_context_budget', plan['blocked']['code'])
        self.assertEqual('busy_card', plan['blocked']['action'])
        self.assertLess(plan['cap'], 12000)
        self.assertEqual(0, self.sql('SELECT count(*) FROM tasks'))

    def test_oversized_and_malformed_bodies(self):
        self.assertEqual(400, self.call('POST', '/api/plan', ['not', 'an', 'object'])[0])
        self.assertEqual(400, self.call('POST', '/api/plan', {'route': 'nope', 'mode': 'balanced', 'text': 'x'})[0])
        self.assertEqual(404, self.call('GET', '/api/nothing')[0])


class Workflow(Server):
    """Session trust, Auto routing, auto-run and follow-ups."""
    claude = {'route': 'claude', 'mode': 'balanced', 'text': 'name three primary colours'}

    def send_ok(self, body):
        status, res, _ = self.call('POST', '/api/send', body)
        self.assertEqual(200, status, res)
        return self.wait(res['id'])

    def test_trust_needs_one_reviewed_send_and_still_screens(self):
        self.worker.return_value = (0, '{"type":"result","result":"red"}', '', None)
        self.enterContext(patch('omega.controller.base.build', return_value=(['x'], '')))
        status, err, _ = self.call('POST', '/api/send', {**self.claude, 'trust': True, 'approved': True})
        self.assertEqual('cloud_send_declined', err['code'])
        self.assertEqual(set(), self.app.trusted)  # trust is never granted without a reviewed send
        code = self.call('POST', '/api/plan', self.claude)[1]['approval']
        self.send_ok({**self.claude, 'approved': True, 'approval': code, 'trust': True})
        self.assertEqual({'claude'}, self.app.trusted)
        plan = self.call('POST', '/api/plan', self.claude)[1]
        self.assertTrue(plan['trusted'])
        self.assertNotIn('approval', plan)
        self.assertEqual('VERIFYING', self.send_ok({**self.claude, 'text': 'and two secondary ones'})['status'])
        status, err, _ = self.call('POST', '/api/send', {**self.claude, 'text': 'password=hunter22 please'})
        self.assertEqual('sensitive_input', err['code'])
        self.assertEqual([], self.call('POST', '/api/settings', {'untrust': 'claude'})[1]['trusted'])
        self.assertEqual('cloud_send_declined', self.call('POST', '/api/send', {**self.claude, 'text': 'again'})[1]['code'])
        self.assertEqual(2, self.sql('SELECT count(*) FROM tasks'))

    def test_auto_prefers_this_pc_then_trusted_cloud(self):
        body = {'route': 'auto', 'mode': 'balanced', 'text': 'hello'}
        plan = self.call('POST', '/api/plan', body)[1]
        self.assertEqual(('gemma', False, None), (plan['route'], plan['cloud'], plan['blocked']))
        with patch('omega.resources.telemetry', return_value=dict(D, resident=1)):
            plan = self.call('POST', '/api/plan', body)[1]
            self.assertEqual(('gemma', 'existing_residency'), (plan['route'], plan['blocked']['code']))
            self.app.trusted.add('claude')
            plan = self.call('POST', '/api/plan', body)[1]
            self.assertEqual(('claude', True, None), (plan['route'], plan['trusted'], plan['blocked']))
            self.assertEqual('existing_residency', self.call('POST', '/api/plan', {**body, 'mode': 'private'})[1]['blocked']['code'])

    def test_autorun_starts_saved_local_tasks_only_when_free(self):
        key = self.call('POST', '/api/send', {'route': 'gemma', 'mode': 'private', 'text': 'later please', 'enqueue': True})[1]['id']
        self.assertIsNone(self.app.autorun_tick())  # off by default
        self.assertTrue(self.call('POST', '/api/settings', {'autorun': True})[1]['autorun'])
        with patch('omega.resources.telemetry', return_value=dict(D, resident=1)):
            self.assertIsNone(self.app.autorun_tick())
        self.assertEqual('QUEUED', self.call('GET', f'/api/task/{key}')[1]['status'])
        self.assertEqual(key, self.app.autorun_tick())
        self.assertEqual('VERIFYING', self.wait(key)['status'])
        self.assertIsNone(self.app.autorun_tick())  # nothing left

    def test_follow_up_carries_the_accepted_answer(self):
        self.worker.return_value = (0, '{"type":"result","result":"forty two"}', '', None)
        key = self.cloud('claude')
        with patch('omega.controller.base.build', return_value=(['x'], '')):
            self.dispatch(key, ('claude',))
        body = {'route': 'gemma', 'mode': 'private', 'text': 'and then?', 'follow': key}
        self.assertEqual('review_and_accept_previous_answer_first', self.call('POST', '/api/plan', body)[1]['code'])
        self.call('GET', f'/api/task/{key}/result')
        self.assertTrue(self.call('POST', f'/api/task/{key}/accept', {})[1]['can_follow'])
        self.assertIsNone(self.call('POST', '/api/plan', body)[1]['blocked'])
        self.worker.return_value = (0, 'OMEGA_FINAL: sample', '', None)
        t = self.send_ok(body)
        self.assertEqual('and then?', t['title'])
        self.assertIn('Previous answer:\nforty two\nNew request:\nand then?', self.worker.call_args.args[0][-1])  # llama.cpp -p PROMPT

    def test_private_answer_never_follows_to_cloud_and_local_follow_needs_review(self):
        self.enterContext(patch('omega.controller.base.build', return_value=(['x'], '')))
        key = self.send_ok({'route': 'gemma', 'mode': 'private', 'text': 'my private plan'})['id']
        self.call('GET', f'/api/task/{key}/result')
        self.call('POST', f'/api/task/{key}/accept', {})
        self.app.trusted.add('claude')
        follow = {'route': 'claude', 'mode': 'balanced', 'text': 'continue', 'follow': key}
        self.assertEqual('private_follow_stays_local', self.call('POST', '/api/plan', follow)[1]['code'])
        self.assertEqual('private_follow_stays_local', self.call('POST', '/api/send', follow)[1]['code'])
        with patch('omega.resources.telemetry', return_value=dict(D, resident=1)):
            plan = self.call('POST', '/api/plan', {**follow, 'route': 'auto'})[1]
        self.assertEqual(('gemma', False), (plan['route'], plan['cloud']))  # Auto stays on this PC
        # A Balanced local answer may go to the cloud, but only through the reviewed dialog even when trusted.
        k2 = self.send_ok({'route': 'gemma', 'mode': 'balanced', 'text': 'ordinary'})['id']
        self.call('GET', f'/api/task/{k2}/result')
        self.call('POST', f'/api/task/{k2}/accept', {})
        plan = self.call('POST', '/api/plan', {**follow, 'follow': k2})[1]
        self.assertFalse(plan['trusted'])
        self.assertIn('approval', plan)
        self.assertEqual('cloud_send_declined', self.call('POST', '/api/send', {**follow, 'follow': k2})[1]['code'])

    def test_lost_worker_race_keeps_local_saved_and_withdraws_cloud(self):
        self.enterContext(patch('omega.controller.base.build', return_value=(['x'], '')))
        from omega.types import Blocked
        with patch.object(self.app.worker, 'start', side_effect=Blocked('worker_busy')):
            res = self.call('POST', '/api/send', {'route': 'gemma', 'mode': 'private', 'text': 'local'})[1]
            self.assertTrue(res['queued'])
            code = self.call('POST', '/api/plan', self.claude)[1]['approval']
            status, err, _ = self.call('POST', '/api/send', {**self.claude, 'approved': True, 'approval': code})
        self.assertEqual((409, 'worker_busy'), (status, err['code']))
        self.assertEqual(['CANCELLED', 'QUEUED'], [r[0] for r in self.db.execute('SELECT status FROM tasks ORDER BY status')])

    def test_one_bad_saved_task_does_not_block_autorun(self):
        bad = self.call('POST', '/api/send', {'route': 'gemma', 'mode': 'private', 'text': 'first', 'enqueue': True})[1]['id']
        good = self.call('POST', '/api/send', {'route': 'gemma', 'mode': 'private', 'text': 'second', 'enqueue': True})[1]['id']
        spec = json.loads(self.sql('SELECT policy_snapshot FROM tasks WHERE id=?', bad))
        self.db.execute('UPDATE tasks SET policy_snapshot=? WHERE id=?', (json.dumps({**spec, 'model': 'removed'}), bad))
        self.db.commit()
        self.app.autorun = True
        self.assertEqual(good, self.app.autorun_tick())
        self.wait(good)
