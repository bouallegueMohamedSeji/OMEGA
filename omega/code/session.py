"""The conductor: one terminal session over any engine, with approvals, undo, limits and a journal.

The UI iterates `run(text)`. When it receives an `Approval`, it must call `reply()` before asking for the next
event. Everything else is display-only.
"""
import os, re, subprocess, time
from datetime import datetime
from pathlib import Path
from omega import checkpoints, health
from omega.database import tx
from omega.types import now, uid, Blocked
from omega.windows_jobs import spawn as default_spawn
from omega.code import checkpoint, engines
from omega.code.broker import Broker, MODES
from omega.code.events import Text, ToolCall, ToolUpdate, Approval, Usage, Quota, Notice, TurnEnd

HEALTH = {'QUOTA_EXHAUSTED', 'RATE_LIMITED', 'AUTH_REQUIRED', 'BILLING_REQUIRED', 'MODEL_UNAVAILABLE'}
RISKY_FILES = ('.mcp.json', '.claude/settings.json', '.claude/settings.local.json', '.codex/config.toml', '.gemini/settings.json')


def protected_paths(cfg, root):
    paths = [os.path.expanduser(p) for p in cfg['isolation'].get('paths', {}).get('deny', [])]
    return paths + [str(Path(root) / d) for d in ('state', 'artifacts', 'config')]


def claude_rules(paths):
    """Claude settings deny rules for the hard-deny paths (absolute paths use the //c/... form)."""
    rules = []
    for p in paths:
        q = Path(p).resolve()
        spec = '//' + q.drive.rstrip(':').lower() + q.as_posix()[len(q.drive):]
        for tool in ('Read', 'Edit', 'Write'):
            rules += [f'{tool}({spec})', f'{tool}({spec}/**)']
    return rules


class Conductor:
    def __init__(self, root, cfg, db, cwd, engine=None, mode=None, spawn=default_spawn, factory=None):
        self.root, self.cfg, self.db = Path(root), cfg, db
        self.cwd = str(Path(cwd).resolve())
        self.conf = cfg['omega']['code']
        self.mode = mode or self.conf['default_mode']
        if self.mode not in MODES:
            raise Blocked('unknown_mode')
        self.choice = engine or self.conf['engine']
        self.spawn, self.factory = spawn, factory or engines.ENGINES
        self.paths = protected_paths(cfg, self.root)
        self.broker = Broker(self.cwd, self.mode, self.paths, cfg['isolation']['deny'])
        self.engine = None
        self.last = None  # (engine name, engine session) to resume after a restart
        self.id = None
        self.seq = 0
        self.refs = []  # (before, after) snapshot refs per turn, newest last
        self.carry = ''  # handoff text for the next engine
        self.quota = {}
        self.pending = None
        self.notes = []  # output of the user's own ! commands, shared with the agent on the next turn
        self.summary = None  # the last turn: seconds, tokens, cost, (files, added, removed)

    # ------------------------------------------------------------ folder trust
    def key(self):
        return os.path.normcase(self.cwd)

    def trusted(self):
        """Trusted, and no engine start-up file was added or changed since the folder was trusted."""
        row = self.db.execute('SELECT trusted_at FROM code_trust WHERE folder=?', (self.key(),)).fetchone()
        if not row:
            return False
        since = datetime.fromisoformat(row[0]).timestamp()
        return not any((Path(self.cwd) / f).is_file() and (Path(self.cwd) / f).stat().st_mtime > since for f in RISKY_FILES)

    def warnings(self):
        """Project files that make an engine run code on start (hooks, MCP servers)."""
        found = [f for f in RISKY_FILES if (Path(self.cwd) / f).is_file()]
        if self.broker.protected(self.key()):
            found.insert(0, 'this folder is protected')
        return found

    def trust(self):
        if self.broker.protected(self.key()):
            raise Blocked('protected_folder')
        with tx(self.db):
            self.db.execute('INSERT OR REPLACE INTO code_trust VALUES(?,?)', (self.key(), now()))

    # ------------------------------------------------------------ engines
    def available(self):
        return [(name, health.blocked(self.db, self.cfg, name)) for name in self.conf['order'] if engines.executable(name)]

    def pick(self):
        if self.choice != 'auto':
            return self.choice
        for name, block in self.available():
            if not block:
                return name
        raise Blocked('no_engine_available')

    def make(self, name, resume=None):
        kwargs = dict(cwd=self.cwd, mode=self.mode, resume=resume, spawn=self.spawn, turn_seconds=self.conf['turn_seconds'])
        if name == 'claude':
            kwargs.update(deny_rules=claude_rules(self.paths), max_turns=self.conf['max_turns'])
        engine = self.factory[name](**kwargs)
        engine.start()
        return engine

    def start(self):
        if self.engine:
            return self.engine
        if not self.trusted():
            raise Blocked('folder_not_trusted')
        name = self.pick()
        resume = self.last[1] if self.last and self.last[0] == name else None
        self.engine = self.make(name, resume)
        stamp = now()
        with tx(self.db):
            if self.id is None:
                self.id = uid()
                self.db.execute('INSERT INTO code_sessions(id,folder,engine,engine_session,mode,parent_id,created_at,updated_at) '
                                'VALUES(?,?,?,?,?,?,?,?)', (self.id, self.key(), name, self.engine.session, self.mode, None, stamp, stamp))
            else:
                self.db.execute('UPDATE code_sessions SET engine=?,engine_session=?,updated_at=? WHERE id=?',
                                (name, self.engine.session, stamp, self.id))
        return self.engine

    def stop(self):
        if self.engine:
            self.last = (self.engine.name, self.engine.session)
            self.engine.close()
            self.engine = None

    def switch(self, name):
        if name != 'auto' and name not in self.factory:
            raise Blocked('unknown_engine')
        if self.engine:
            self.carry = self.handoff()
            self.stop()
        self.choice = name

    def set_mode(self, mode):
        if mode not in MODES:
            raise Blocked('unknown_mode')
        was_read = self.mode == 'read'
        self.mode = self.broker.mode = mode
        if self.engine and was_read != (mode == 'read'):
            self.stop()  # the engine's own read-only setting changes: the next turn resumes it in the new mode

    # ------------------------------------------------------------ one turn
    def snap(self, label):
        try:
            return checkpoint.snapshot(self.cwd, label)
        except (OSError, ValueError):
            return None

    def run(self, text):
        engine = self.start()
        self.seq += 1
        before = self.snap(f'{self.id[:8]}-{self.seq}-before')
        prompt_ref, prompt_hash = checkpoints.save(self.root, text)
        turn = uid()
        with tx(self.db):
            self.db.execute('INSERT INTO code_turns(id,session_id,seq,engine,status,checkpoint,started_at,prompt_ref,prompt_hash) '
                            'VALUES(?,?,?,?,?,?,?,?,?)', (turn, self.id, self.seq, engine.name, 'running', before, now(), prompt_ref, prompt_hash))
        if self.notes:
            text = 'Commands I ran myself in this folder since your last turn:\n' + '\n\n'.join(self.notes) + '\n\n' + text
            self.notes = []
        if self.carry:
            text = ('Context from the previous engine in this session (Omega handoff):\n' + self.carry +
                    '\n\nContinue with the user request:\n' + text)
            self.carry = ''
        started = time.monotonic()
        answer, counts, usage = [], dict(tool_calls=0, approvals=0, denials=0), Usage()
        approved, calls, last, repeats = set(), {}, None, 0
        end = TurnEnd('failed', 'no_end')
        try:
            if not engine.gates_edits and self.mode in ('read', 'ask') and self.seq == 1:
                yield Notice('engine_edits_without_asking', engine.name)
            for ev in engine.turn(text):
                if isinstance(ev, Text):
                    answer.append(ev.delta)
                elif isinstance(ev, ToolCall):
                    counts['tool_calls'] += 1
                    calls[ev.id] = ev
                    sig = ev.sig or (ev.kind, ev.title, ev.paths, ev.command)
                    repeats = repeats + 1 if sig == last else 1
                    last = sig
                    verdict, why = self.broker.decide(ev.kind, ev.paths, ev.command)
                    if verdict == 'deny' and why.startswith('protected'):
                        engine.interrupt()
                        yield ev
                        yield Notice('protected_action_stopped', f'{ev.title} ({why})')
                        continue
                    if repeats >= self.conf['repeat_limit'] and ev.kind != 'think':
                        engine.interrupt()
                        yield ev
                        yield Notice('loop_stopped', ev.title)
                        continue
                elif isinstance(ev, Approval):
                    verdict, why = self.broker.decide(ev.kind, ev.paths, ev.command)
                    if verdict == 'allow':
                        engine.answer(ev.id, 'once')
                        approved.add(self.mark(ev.paths, ev.command))
                        counts['approvals'] += 1
                        continue
                    if verdict == 'deny':
                        engine.answer(ev.id, 'reject')
                        counts['denials'] += 1
                        if why.startswith('protected'):
                            engine.interrupt()
                        yield Notice('denied', f'{ev.title} ({why})')
                        continue
                    self.pending = (ev, approved, counts)
                    yield ev  # the UI calls reply() before the next event
                    continue
                elif isinstance(ev, ToolUpdate) and ev.id in calls:
                    call = calls[ev.id]
                    if ev.status == 'completed' and call.kind not in ('read', 'search', 'think') and self.mark(call.paths, call.command) not in approved:
                        if self.broker.decide(call.kind, call.paths, call.command)[0] != 'allow':
                            yield Notice('acted_without_asking', f'{engine.name}: {call.title}')
                elif isinstance(ev, Usage):
                    usage = ev
                elif isinstance(ev, Quota):
                    self.quota[engine.name] = ev
                elif isinstance(ev, TurnEnd):
                    end = ev
                yield ev
        except GeneratorExit:
            engine.interrupt()
            engine.broken = True
            end = TurnEnd('interrupted', 'closed')
            raise
        finally:
            self.pending = None
            after = self.snap(f'{self.id[:8]}-{self.seq}-after') if before else None
            self.refs.append((before, after))
            try:
                files = checkpoint.shortstat(self.cwd, before, after) if before and after else None
            except OSError:
                files = None
            self.summary = dict(seconds=time.monotonic() - started, input=usage.input, output=usage.output,
                                cost=usage.cost_usd, files=files, engine=engine.name)
            self.finish(turn, engine, end, ''.join(answer), counts, usage)

    @staticmethod
    def mark(paths, command):
        """What an approval was about, comparable with the tool call it covered (engines use different ids)."""
        return tuple(sorted(os.path.normcase(os.path.abspath(p)) for p in paths)), command.strip()

    def finish(self, turn, engine, end, answer, counts, usage):
        answer_ref, answer_hash = checkpoints.save(self.root, answer) if answer else (None, None)
        state = 'AUTH_REQUIRED' if end.reason == 'no_credential' else end.reason
        with tx(self.db):
            self.db.execute('UPDATE code_turns SET status=?,reason=?,ended_at=?,tool_calls=?,approvals=?,denials=?,'
                            'input_tokens=?,output_tokens=?,answer_ref=?,answer_hash=? WHERE id=?',
                            (end.status, end.reason, now(), counts['tool_calls'], counts['approvals'], counts['denials'],
                             usage.input, usage.output, answer_ref, answer_hash, turn))
            self.db.execute('UPDATE code_sessions SET engine_session=?,updated_at=? WHERE id=?', (engine.session, now(), self.id))
            if end.status == 'failed' and state in HEALTH and engine.name in self.cfg['providers']:
                health.update(self.db, self.cfg, engine.name, state, 3600)
        if end.status == 'failed' and state in HEALTH and self.choice == 'auto':
            self.switch('auto')  # the next turn starts on the next healthy engine, with a handoff
        elif engine.broken and self.engine is engine:
            self.stop()  # out of step after a time limit, silence or abandoned stop: the next turn resumes it fresh

    def reply(self, approval, choice):
        if not self.pending or self.pending[0] is not approval:
            raise Blocked('stale_approval')
        ev, approved, counts = self.pending
        self.engine.answer(ev.id, choice)
        if choice in ('once', 'always'):
            approved.add(self.mark(ev.paths, ev.command))
            counts['approvals'] += 1
        else:
            counts['denials'] += 1
        if choice in ('always', 'reject_always'):
            self.broker.remember(ev.kind, ev.paths, ev.command, 'allow' if choice == 'always' else 'deny')
        self.pending = None

    def interrupt(self):
        if self.engine:
            self.engine.interrupt()

    # ------------------------------------------------------------ undo and history
    def last_turn(self):
        for i in range(len(self.refs) - 1, -1, -1):
            if all(self.refs[i]):
                return i
        raise Blocked('nothing_to_undo')

    def undo_plan(self):
        """(restore, kept) for the newest undoable turn, without changing anything."""
        return checkpoint.plan(self.cwd, *self.refs[self.last_turn()])

    def undo(self):
        i = self.last_turn()
        restore, kept = checkpoint.undo(self.cwd, *self.refs[i])
        del self.refs[i:]
        return restore, kept

    def diff(self):
        first = next((b for b, _ in self.refs if b), None)
        return checkpoint.diffstat(self.cwd, first) if first else ''

    def handoff(self, limit=8000):
        """What the next engine needs, from the journal only: recent requests, answers and the diffstat."""
        parts = []
        for prompt_ref, prompt_hash, answer_ref, answer_hash in self.db.execute(
                'SELECT prompt_ref,prompt_hash,answer_ref,answer_hash FROM code_turns WHERE session_id=? ORDER BY seq DESC LIMIT 5',
                (self.id,)):
            try:
                q = checkpoints.read(self.root, prompt_ref, prompt_hash)
                a = checkpoints.read(self.root, answer_ref, answer_hash) if answer_ref else '(no answer)'
            except (OSError, ValueError):
                continue
            parts.insert(0, f'User: {q[:1200]}\nAgent: {a[-1500:]}')
        try:
            stat = self.diff()
        except OSError:
            stat = ''
        text = '\n\n'.join(parts) + (f'\n\nFiles changed so far:\n{stat}' if stat else '')
        return text[-limit:]

    def sessions(self, limit=20):
        return [dict(id=r[0], engine=r[1], mode=r[2], updated=r[3], turns=r[4]) for r in self.db.execute(
            'SELECT s.id,s.engine,s.mode,s.updated_at,(SELECT count(*) FROM code_turns t WHERE t.session_id=s.id) '
            'FROM code_sessions s WHERE folder=? ORDER BY updated_at DESC LIMIT ?', (self.key(), limit))]

    def shell(self, command, seconds=120):
        """Run the user's own command in this folder (PowerShell); its output goes to the agent next turn."""
        exe = 'pwsh' if __import__('shutil').which('pwsh') else 'powershell'
        try:
            r = subprocess.run([exe, '-NoProfile', '-NonInteractive', '-Command', command], cwd=self.cwd, capture_output=True,
                               timeout=seconds, creationflags=subprocess.CREATE_NO_WINDOW)
            code, out = r.returncode, (r.stdout + r.stderr).decode('utf-8', 'replace')
        except subprocess.TimeoutExpired as exc:
            code, out = 'timeout', ((exc.stdout or b'') + (exc.stderr or b'')).decode('utf-8', 'replace')
        out = out.strip()
        self.notes.append(f'$ {command}\n(exit {code})\n{out[-4000:]}')
        return code, out

    def latest(self):
        found = self.sessions(1)
        if not found:
            raise Blocked('task_missing_or_ambiguous')
        return found[0]['id']

    def new(self):
        self.close()
        self.id, self.seq, self.refs, self.carry, self.last = None, 0, [], '', None

    def resume(self, prefix):
        if not re.fullmatch(r'[A-Za-z0-9-]{4,64}', prefix or ''):
            raise Blocked('task_id_too_short')
        rows = self.db.execute('SELECT id,engine,engine_session,mode FROM code_sessions WHERE substr(id,1,?)=? AND folder=?',
                               (len(prefix), prefix, self.key())).fetchall()
        if len(rows) != 1:
            raise Blocked('task_missing_or_ambiguous')
        sid, name, engine_session, mode = rows[0]
        self.new()
        self.id, self.choice, self.mode = sid, name, mode
        self.broker.mode = mode
        self.last = (name, engine_session)
        self.seq = self.db.execute('SELECT coalesce(max(seq),0) FROM code_turns WHERE session_id=?', (sid,)).fetchone()[0]
        self.start()
        return sid

    def close(self):
        if self.engine:
            self.engine.close()
            self.engine = None
