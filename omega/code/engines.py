"""Engine adapters: drive installed agent CLIs through their structured protocols.

Claude: stream-json with host permission prompts. Codex: app-server JSON-RPC. Gemini: agy ACP.
Frame shapes were captured from real runs on 14 Dec 2026 (docs/CODE_PROTOCOLS.md).
"""
import difflib, json, os, queue, re, shutil, time, tomllib
from pathlib import Path
from omega import windows_jobs as win
from omega.health import classify
from omega.code.events import Text, Thought, ToolCall, ToolUpdate, Diff, Approval, Usage, Quota, Notice, TurnEnd

SAFE_ID = re.compile(r'^[A-Za-z0-9_-]{1,128}$')
IDLE_SECONDS = 300  # no frame at all for this long ends the turn (known stream hangs after a result)
STOP_SECONDS = 20  # after Ctrl+C, how long the engine gets to end its turn


def executable(name):
    """A real .exe, never a .cmd shim (quoting and process-tree problems)."""
    if name == 'codex':
        vendor = Path(os.environ.get('APPDATA', '')) / 'npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe'
        for candidate in (shutil.which('codex'), str(vendor), str(Path.home() / '.codex/.sandbox-bin/codex.exe')):
            if candidate and candidate.lower().endswith('.exe') and Path(candidate).is_file():
                return candidate
        return None
    path = shutil.which(name)
    return path if path and path.lower().endswith('.exe') else None


def clip(text, lines=40):
    rows = text.splitlines()
    return '\n'.join(rows[:lines] + ([f'… {len(rows) - lines} more lines'] if len(rows) > lines else []))


def unified(old, new):
    """A compact diff body: changed lines with one line of context, no file headers."""
    rows = difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm='', n=1)
    return '\n'.join(r for r in rows if not r.startswith(('---', '+++')))


def tail(text, lines=40, chars=4000):
    text = text if isinstance(text, str) else json.dumps(text)
    return '\n'.join(text[-chars:].splitlines()[-lines:])


class Engine:
    name = ''
    gates_edits = True  # False: the engine edits files without asking its client first

    def __init__(self, cwd, mode='ask', resume=None, spawn=win.spawn, exe=None, turn_seconds=1800):
        if resume is not None and not SAFE_ID.match(resume):
            raise ValueError('unsafe session id')
        self.cwd, self.mode, self.resume = str(cwd), mode, resume
        self.spawn, self.turn_seconds = spawn, turn_seconds
        self.exe = exe or executable(self.cmd_name)
        self.proc = None
        self.session = resume
        self.pending = {}  # approval id -> data needed to answer it
        self.closed = False
        self.broken = False  # the stream is out of step: restart before the next turn

    cmd_name = ''

    def env(self):
        env = dict(os.environ)
        env.update(NO_COLOR='1', PYTHONUTF8='1', CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS='5000')
        return env

    def send(self, obj):
        self.proc.send(json.dumps(obj, ensure_ascii=False).encode('utf-8') + b'\n')

    def frames(self, deadline):
        """Decoded frames until end of stream; a Notice on malformed lines; TurnEnd(limit) on silence.

        Ctrl+C asks the engine to stop and keeps reading, so the turn ends cleanly; a second Ctrl+C, or no
        end within STOP_SECONDS, abandons it (the conductor then restarts the engine for the next turn)."""
        stopping = None
        while True:
            limit = stopping if stopping else deadline
            wait = min(IDLE_SECONDS, max(0.0, limit - time.monotonic()))
            try:
                raw = self.proc.line(timeout=wait or 0.01)
            except KeyboardInterrupt:
                if stopping:
                    self.broken = True
                    yield TurnEnd('interrupted', 'abandoned')
                    return
                stopping = time.monotonic() + STOP_SECONDS
                try:
                    self.interrupt()
                except Exception:
                    pass
                yield Notice('stopping')
                continue
            except queue.Empty:
                self.broken = True
                if stopping:
                    yield TurnEnd('interrupted', 'abandoned')
                else:
                    yield TurnEnd('limit', 'turn_time_limit' if time.monotonic() >= deadline else 'engine_silent')
                return
            if raw is None:
                self.broken = True
                yield TurnEnd('failed', 'engine_exited')
                return
            if not raw.strip():
                continue
            try:
                yield json.loads(raw.decode('utf-8', 'replace'))
            except ValueError:
                yield Notice('engine_protocol_error')

    def close(self):
        if self.proc and not self.closed:
            self.closed = True
            self.proc.close()


# ---------------------------------------------------------------- Claude Code
CLAUDE_KINDS = {'Read': 'read', 'Glob': 'search', 'Grep': 'search', 'LS': 'search', 'Write': 'edit', 'Edit': 'edit',
                'MultiEdit': 'edit', 'NotebookEdit': 'edit', 'Bash': 'execute', 'PowerShell': 'execute',
                'WebFetch': 'fetch', 'WebSearch': 'fetch', 'TodoWrite': 'think'}


def claude_preview(tool, inp):
    if tool == 'Write' and isinstance(inp.get('content'), str):
        return clip('\n'.join('+' + line for line in inp['content'].splitlines()))
    edits = inp.get('edits') if tool == 'MultiEdit' else [inp] if tool == 'Edit' else []
    return clip('\n'.join(unified(str(e.get('old_string', '')), str(e.get('new_string', ''))) for e in edits or [] if isinstance(e, dict)))


def claude_paths(inp):
    return tuple(str(inp[k]) for k in ('file_path', 'path', 'notebook_path') if isinstance(inp.get(k), str))


class Claude(Engine):
    name = cmd_name = 'claude'

    def __init__(self, *a, deny_rules=(), max_turns=60, **k):
        super().__init__(*a, **k)
        self.deny_rules, self.max_turns = list(deny_rules), max_turns

    def args(self):
        args = [self.exe, '-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose',
                '--include-partial-messages', '--permission-prompts', 'host', '--permission-prompt-tool', 'stdio',
                '--permission-mode', 'plan' if self.mode == 'read' else 'manual', '--max-turns', str(self.max_turns),
                '--strict-mcp-config']  # no MCP servers from the user's or the project's config
        if self.deny_rules:
            args += ['--settings', json.dumps({'permissions': {'deny': self.deny_rules}})]
        if self.resume:
            args += ['--resume', self.resume]
        return args

    def start(self):
        self.proc = self.spawn(self.args(), self.cwd, self.env())
        self.send({'type': 'control_request', 'request_id': 'omega_init', 'request': {'subtype': 'initialize', 'hooks': None}})
        return self.session

    def turn(self, text):
        self.send({'type': 'user', 'message': {'role': 'user', 'content': text}, 'parent_tool_use_id': None,
                   'session_id': self.session or ''})
        streamed = False
        for o in self.frames(time.monotonic() + self.turn_seconds):
            if not isinstance(o, dict):
                yield o
                if isinstance(o, TurnEnd):
                    return
                continue
            self.session = o.get('session_id') or self.session
            t = o.get('type')
            if t == 'stream_event':
                d = o.get('event', {}).get('delta', {})
                if d.get('type') == 'text_delta':
                    streamed = True
                    yield Text(d.get('text', ''))
                elif d.get('type') == 'thinking_delta':
                    yield Thought(d.get('thinking', ''))
            elif t == 'assistant':
                for block in o.get('message', {}).get('content', []):
                    if block.get('type') == 'tool_use':
                        inp = block.get('input') or {}
                        yield ToolCall(block['id'], CLAUDE_KINDS.get(block.get('name'), 'other'), block.get('name', ''),
                                       claude_paths(inp), str(inp.get('command', '')),
                                       block.get('name', '') + json.dumps(inp, sort_keys=True, default=str))
                    elif block.get('type') == 'text' and not streamed:
                        yield Text(block.get('text', ''))
            elif t == 'user':
                content = o.get('message', {}).get('content')
                for block in content if isinstance(content, list) else []:
                    if block.get('type') == 'tool_result':
                        yield ToolUpdate(block.get('tool_use_id', ''), 'failed' if block.get('is_error') else 'completed',
                                         tail(block.get('content', '')))
            elif t == 'control_request' and o.get('request', {}).get('subtype') == 'can_use_tool':
                r = o['request']
                inp = r.get('input') or {}
                self.pending[o['request_id']] = inp
                tool = r.get('tool_name', '')
                yield Approval(o['request_id'], CLAUDE_KINDS.get(tool, 'other'), r.get('description') or tool,
                               claude_paths(inp), str(inp.get('command', '')), tool, claude_preview(tool, inp))
            elif t == 'rate_limit_event':
                info = o.get('rate_limit_info', {})
                if isinstance(info.get('utilization'), (int, float)):
                    yield Quota(float(info['utilization']), info.get('resetsAt'))
            elif t == 'result':
                u = o.get('usage') or {}
                yield Usage(int(u.get('input_tokens') or 0) + int(u.get('cache_read_input_tokens') or 0),
                            int(u.get('output_tokens') or 0), o.get('total_cost_usd'))
                if o.get('is_error'):
                    yield TurnEnd('failed', o.get('api_error') or classify(str(o.get('result', ''))))
                else:
                    yield TurnEnd('interrupted' if o.get('terminal_reason') == 'interrupted' else 'done')
                return

    def answer(self, approval_id, choice):
        inp = self.pending.pop(approval_id, {})
        if choice in ('once', 'always'):
            resp = {'behavior': 'allow', 'updatedInput': inp}
        else:
            resp = {'behavior': 'deny', 'message': 'The user declined this action in Omega.'}
        self.send({'type': 'control_response', 'response': {'subtype': 'success', 'request_id': approval_id, 'response': resp}})

    def interrupt(self):
        self.send({'type': 'control_request', 'request_id': 'omega_interrupt_%d' % time.monotonic_ns(),
                   'request': {'subtype': 'interrupt'}})


# ---------------------------------------------------------------- JSON-RPC base
class Rpc(Engine):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.next_id = 0
        self.backlog = []  # frames read while waiting for a response

    def request(self, method, params):
        self.next_id += 1
        self.send(self.frame({'id': self.next_id, 'method': method, 'params': params}))
        return self.next_id

    def frame(self, obj):
        return obj

    def call(self, method, params, seconds=60):
        """Send a request and wait for its result; other frames are kept for the turn."""
        rid = self.request(method, params)
        for o in self.frames(time.monotonic() + seconds):
            if isinstance(o, TurnEnd):
                raise RuntimeError(o.reason)
            if isinstance(o, dict) and o.get('id') == rid and 'method' not in o:
                if 'error' in o:
                    raise RuntimeError(classify(str(o['error'].get('message', ''))))
                return o.get('result') or {}
            self.backlog.append(o)
        raise RuntimeError('engine_exited')

    def stream(self, deadline):
        while self.backlog:
            yield self.backlog.pop(0)
        yield from self.frames(deadline)


# ---------------------------------------------------------------- Codex app-server
CODEX_ITEMS = {'commandExecution': 'execute', 'fileChange': 'edit', 'mcpToolCall': 'other', 'webSearch': 'fetch'}
CODEX_CHOICE = {'once': 'accept', 'always': 'acceptForSession', 'reject': 'decline', 'reject_always': 'decline'}
CODEX_ERRORS = {'usageLimitExceeded': 'QUOTA_EXHAUSTED', 'unauthorized': 'AUTH_REQUIRED'}


def codex_isolation():
    """Thread config that switches off the user's MCP servers, plugins and ChatGPT apps for this thread only.

    Verified 14 Dec 2026 with mcpServerStatus/list: with these overrides no MCP server is live."""
    home = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    try:
        servers = tomllib.loads((home / 'config.toml').read_text(encoding='utf-8')).get('mcp_servers') or {}
    except (OSError, ValueError):
        servers = {}
    return {'features': {'plugins': False, 'apps': False}, 'mcp_servers': {name: {'enabled': False} for name in servers}}


def codex_paths(item):
    return tuple(str(c.get('path')) for c in item.get('changes') or [] if isinstance(c, dict) and c.get('path'))


class Codex(Rpc):
    name = cmd_name = 'codex'

    def start(self):
        self.proc = self.spawn([self.exe, 'app-server'], self.cwd, self.env())
        self.call('initialize', {'clientInfo': {'name': 'omega', 'version': '4.1'}})
        self.send({'method': 'initialized'})
        sandbox = 'read-only' if self.mode == 'read' else 'workspace-write'
        if self.resume:
            result = self.call('thread/resume', {'threadId': self.resume})
        else:
            result = self.call('thread/start', {'cwd': self.cwd, 'approvalPolicy': 'untrusted', 'sandbox': sandbox,
                                                'config': codex_isolation()})
        self.session = result['thread']['id']
        self.turn_id = None
        self.stop_asked = False
        self.items = {}  # item id -> paths, for approvals that name only the item
        return self.session

    def turn(self, text):
        self.turn_id, self.stop_asked = None, False
        self.request('turn/start', {'threadId': self.session, 'input': [{'type': 'text', 'text': text}]})
        deltas, error = set(), ''
        for o in self.stream(time.monotonic() + self.turn_seconds):
            if not isinstance(o, dict):
                yield o
                if isinstance(o, TurnEnd):
                    return
                continue
            m, p = o.get('method', ''), o.get('params') or {}
            item = p.get('item') or {}
            if 'result' in o and isinstance(o['result'], dict) and 'turn' in o['result']:
                self.turn_id = o['result']['turn'].get('id')
                if self.stop_asked:
                    self.interrupt()
            elif m == 'item/agentMessage/delta':
                deltas.add(p.get('itemId'))
                yield Text(p.get('delta', ''))
            elif m == 'item/reasoning/summaryTextDelta':
                yield Thought(p.get('delta', ''))
            elif m == 'item/started' and item.get('type') in CODEX_ITEMS:
                title = item.get('command') or (item.get('server', '') + ':' + item.get('tool', '')) or item['type']
                diffs = '\n'.join(str(c.get('diff') or '') for c in item.get('changes') or [] if isinstance(c, dict))
                self.items[item.get('id')] = (codex_paths(item), clip(diffs))
                yield ToolCall(item.get('id', ''), CODEX_ITEMS[item['type']], str(title)[:200], codex_paths(item),
                               str(item.get('command') or ''), json.dumps(item, sort_keys=True, default=str))
            elif m == 'item/completed':
                if item.get('type') in CODEX_ITEMS:
                    yield ToolUpdate(item.get('id', ''), 'failed' if item.get('status') in ('failed', 'declined') else 'completed',
                                     tail(item.get('aggregatedOutput') or ''))
                elif item.get('type') == 'agentMessage' and item.get('id') not in deltas and item.get('text'):
                    yield Text(item['text'] + '\n')
            elif m.endswith('/requestApproval') and 'id' in o:
                kind = 'execute' if 'commandExecution' in m else 'edit' if 'fileChange' in m else 'other'
                self.pending[str(o['id'])] = o['id']
                known, preview = self.items.get(p.get('itemId'), ((), ''))
                paths = tuple(str(x) for x in p.get('paths') or ()) + known
                if p.get('grantRoot'):
                    paths += (str(p['grantRoot']),)  # a request to write anywhere under this folder from now on
                yield Approval(str(o['id']), kind, str(p.get('command') or p.get('reason') or kind)[:200],
                               tuple(dict.fromkeys(paths)), str(p.get('command') or ''), kind, preview)
            elif m == 'thread/tokenUsage/updated':
                u = (p.get('tokenUsage') or {}).get('last') or {}
                yield Usage(int(u.get('inputTokens') or 0), int(u.get('outputTokens') or 0))
            elif m == 'warning' and 'executable was not found' in str(p.get('message', '')):
                yield Notice('codex_limited_install')
            elif m == 'error':
                err = p.get('error') or {}
                info = err.get('codexErrorInfo')
                info = info if isinstance(info, str) else next(iter(info), '') if isinstance(info, dict) else ''
                error = CODEX_ERRORS.get(info, '') or classify(str(err.get('message', '')))
            elif m == 'turn/completed':
                status = (p.get('turn') or {}).get('status')
                yield TurnEnd('done' if status == 'completed' else 'interrupted' if status == 'interrupted' else 'failed',
                              error if status != 'completed' else '')
                return

    def answer(self, approval_id, choice):
        rid = self.pending.pop(approval_id, approval_id)
        self.send({'id': rid, 'result': {'decision': CODEX_CHOICE[choice]}})

    def interrupt(self):
        if self.turn_id:
            self.request('turn/interrupt', {'threadId': self.session, 'turnId': self.turn_id})
        else:
            self.stop_asked = True  # sent as soon as the turn id arrives


# ---------------------------------------------------------------- Agent Client Protocol (agy, and later others)
ACP_NAMES = {'write_file': 'edit', 'replace_file_content': 'edit', 'multi_replace_file_content': 'edit', 'edit': 'edit',
             'run_command': 'execute', 'read_file': 'read', 'view_file': 'read', 'list_dir': 'search',
             'grep_search': 'search', 'find_by_name': 'search', 'search_web': 'fetch', 'read_url_content': 'fetch'}
ACP_CHOICE = {'once': 'allow_once', 'always': 'allow_always', 'reject': 'reject_once', 'reject_always': 'reject_always'}


def acp_kind(call):
    kind = call.get('kind')
    return kind if kind in ('read', 'search', 'edit', 'delete', 'move', 'execute', 'fetch', 'think') else \
        ACP_NAMES.get(call.get('name') or '', 'other')


def acp_paths(call):
    args = call.get('args') or call.get('rawInput') or {}
    found = [loc.get('path') for loc in call.get('locations') or [] if isinstance(loc, dict)]
    found += [args.get(k) for k in ('Path', 'path', 'AbsolutePath', 'TargetFile', 'file_path') if isinstance(args, dict)]
    fix = lambda s: s[1:] if re.match(r'^/[A-Za-z]:/', s) else s  # /C:/... from file URLs
    return tuple(dict.fromkeys(fix(str(x)) for x in found if x))


def acp_command(call):
    args = call.get('args') or call.get('rawInput') or {}
    return str(args.get('CommandLine') or args.get('command') or '') if isinstance(args, dict) else ''


class Acp(Rpc):
    name = cmd_name = 'agy'
    gates_edits = False  # agy write_file never sends session/request_permission and ignores client fs (spike, 14 Dec 2026)
    acp_args = ('acp',)

    def frame(self, obj):
        return {'jsonrpc': '2.0', **obj}

    def start(self):
        self.proc = self.spawn([self.exe, *self.acp_args], self.cwd, self.env())
        self.call('initialize', {'protocolVersion': 1,
                                 'clientCapabilities': {'fs': {'readTextFile': False, 'writeTextFile': False}, 'terminal': False}})
        if self.resume:
            self.call('session/load', {'sessionId': self.resume, 'cwd': self.cwd, 'mcpServers': []})
        else:
            self.session = self.call('session/new', {'cwd': self.cwd, 'mcpServers': []})['sessionId']
        try:
            self.call('session/set_mode', {'sessionId': self.session, 'modeId': 'plan' if self.mode == 'read' else 'default'})
        except RuntimeError:
            pass  # optional in ACP
        return self.session

    def turn(self, text):
        rid = self.request('session/prompt', {'sessionId': self.session, 'prompt': [{'type': 'text', 'text': text}]})
        for o in self.stream(time.monotonic() + self.turn_seconds):
            if not isinstance(o, dict):
                yield o
                if isinstance(o, TurnEnd):
                    return
                continue
            if o.get('id') == rid and 'method' not in o:
                if 'error' in o:
                    yield TurnEnd('failed', classify(str(o['error'].get('message', ''))))
                else:
                    reason = (o.get('result') or {}).get('stopReason')
                    yield TurnEnd('interrupted' if reason == 'cancelled' else 'done', '' if reason in ('end_turn', None) else reason)
                return
            m, p = o.get('method'), o.get('params') or {}
            if m == 'session/update':
                u = p.get('update') or {}
                kind = u.get('sessionUpdate')
                content = u.get('content') or {}
                if kind == 'agent_message_chunk' and isinstance(content, dict):
                    yield Text(content.get('text', ''))
                elif kind == 'agent_thought_chunk' and isinstance(content, dict):
                    yield Thought(content.get('text', ''))
                elif kind == 'tool_call':
                    yield ToolCall(u.get('toolCallId', ''), acp_kind(u), str(u.get('title') or u.get('name') or '')[:200],
                                   acp_paths(u), acp_command(u),
                                   str(u.get('name')) + json.dumps(u.get('args') or u.get('rawInput'), sort_keys=True, default=str))
                elif kind == 'tool_call_update':
                    for c in u.get('content') or []:
                        if isinstance(c, dict) and c.get('type') == 'diff':
                            path = str(c.get('path', ''))
                            yield Diff(path[1:] if re.match(r'^/[A-Za-z]:/', path) else path, c.get('oldText') or '', c.get('newText') or '')
                    if u.get('status') in ('completed', 'failed'):
                        texts = [((c.get('content') or {}).get('text') or '') for c in u.get('content') or [] if isinstance(c, dict)]
                        yield ToolUpdate(u.get('toolCallId', ''), u['status'], tail('\n'.join(texts)))
                elif kind == 'usage_update':
                    meta = ((u.get('_meta') or {}).get('antigravity') or {}).get('turnUsage') or {}
                    if meta:
                        yield Usage(int(meta.get('inputTokens') or 0), int(meta.get('outputTokens') or 0))
            elif m == 'session/request_permission' and 'id' in o:
                call = p.get('toolCall') or {}
                options = {x.get('kind'): x.get('optionId') for x in p.get('options') or []}
                self.pending[str(o['id'])] = (o['id'], options)
                diffs = [unified(c.get('oldText') or '', c.get('newText') or '') for c in call.get('content') or []
                         if isinstance(c, dict) and c.get('type') == 'diff']
                yield Approval(str(o['id']), acp_kind(call), str(call.get('title') or call.get('name') or '')[:200],
                               acp_paths(call), acp_command(call), str(call.get('name') or ''), clip('\n'.join(diffs)))

    def answer(self, approval_id, choice):
        rid, options = self.pending.pop(approval_id, (approval_id, {}))
        wanted = ACP_CHOICE[choice]
        fallback = ('allow_once', 'allow_always') if choice in ('once', 'always') else ('reject_once', 'reject_always')
        option = options.get(wanted) or next((options[k] for k in fallback if options.get(k)), None)
        if option is None:
            self.send(self.frame({'id': rid, 'result': {'outcome': {'outcome': 'cancelled'}}}))
        else:
            self.send(self.frame({'id': rid, 'result': {'outcome': {'outcome': 'selected', 'optionId': option}}}))

    def interrupt(self):
        self.send(self.frame({'method': 'session/cancel', 'params': {'sessionId': self.session}}))


ENGINES = {'claude': Claude, 'codex': Codex, 'agy': Acp}
LABELS = {'claude': 'Claude', 'codex': 'Codex', 'agy': 'Gemini'}
