"""Vessel is a foreground view of Omega. All task actions use cli.execute."""
import json
import re
import shutil
import textwrap
from omega import review
import sys
from contextlib import nullcontext
from types import SimpleNamespace

from omega import cli, resources
from omega.types import Blocked, CLOUD, IDLE
from omega.adapters.deterministic import TOOLS
from omega.redaction import looks_sensitive

ACTIONS = ('proof', 'inspect', 'events', 'result', 'resume', 'cancel', 'accept')
COMMANDS = {
    'board': 'Show pending decisions first', 'proof': 'Explain what was checked',
    'help': 'Show this guide', 'model': 'Choose a local model or a cloud adapter',
    'mode': 'Change effort and allowed routes', 'plan': 'Check admission without inference',
    'ask': 'Send literal text, including a leading slash',
    'follow': 'Include the last accepted exchange on this route',
    'enqueue': 'Save a local request without running it',
    'agents': 'Native agents, access and measured outcomes', 'map': 'Search Omega code symbols',
    'skills': 'Search by skill name or source', 'tools': 'List built-in text tools',
    'stats': 'Count words, characters, lines and bytes', 'json': 'Normalize JSON',
    'sha256': 'Hash literal UTF-8 text', 'lines': 'Sort distinct lines',
    'frequencies': 'Count common words', 'tasks': 'Recent tasks', 'queue': 'Pending tasks',
    'result': 'Read a saved answer', 'accept': 'Approve a reviewed answer',
    'inspect': 'Task policy and attempts', 'events': 'Recent task events',
    'resume': 'Continue a queued or paused task', 'cancel': 'Cancel a task',
    'status': 'Refresh controller and provider status', 'gpu': 'Check local resources',
    'new': 'Forget the current exchange and editor history', 'exit': 'Leave Vessel',
}
REASONS = {
    'existing_residency': 'Another model is resident. Omega leaves it running.',
    'external_renderer': 'An external renderer is running.',
    'gpu_busy': 'GPU utilization is above the start threshold.',
    'telemetry_missing': 'A resource reading is missing.',
    'weight_not_verified': 'Model files could not be verified.',
    'local_context_budget': 'Shorten the local request or omit /follow.',
    'task_missing_or_ambiguous': 'Use a longer unique task ID from /tasks.',
    'sensitive_input': 'Possible sensitive text. Remove it before sending.',
}
ESCAPES = re.compile(r'[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]')


def clean(value):
    return ESCAPES.sub('', str(value).replace('\r\n', '\n').replace('\r', '\n'))


def gauge(g):
    def fmt(x):
        return '?' if x is None else f'{x/1024:.1f}'
    return (f"GPU {fmt(g['vram'])}/{fmt(g['gpu_total'])} GiB free"
            f"    RAM {fmt(g['ram'])} GiB free    Resident {g['resident'] if g['resident'] is not None else '?'}")


def reason(code):
    if code in REASONS:
        return REASONS[code]
    from omega import messages
    return messages.M[code][0] if code in messages.M else str(code).replace('_', ' ')


def exact_split(line):
    # Strip exactly one delimiter so hash and text tools preserve literal whitespace.
    token, sep, rest = re.match(r'(\S+)(\s?)(.*)\Z', line, re.S).groups()
    return token[1:].lower(), rest if sep else ''


class Session:
    def __init__(self, root, cfg, db, confirm=lambda _: False):
        self.root, self.cfg, self.db, self.confirm = root, cfg, db, confirm
        self.progress = nullcontext
        self.mode = cfg['omega']['default_mode']
        self.models = cfg['resources']['models']
        self.model = 'gemma'
        self.last = self.exchange = None
        self.task_ids = []
        self.shown = {}  # task id -> artifact hash of the answer displayed here

    def call(self, command, **options):
        slow = command in ('run', 'resume', 'status', 'gpu')
        with self.progress() if slow else nullcontext():
            return cli.execute(SimpleNamespace(cmd=command, **options), self.root, self.cfg, self.db)

    @property
    def cloud(self):
        return self.model in CLOUD

    @property
    def route(self):
        return f'{self.model} / {review.provider_model(self.cfg, self.model, self.mode)}' if self.cloud else f'local / {self.model}'

    def choices(self, cmd):
        if cmd == 'mode':
            return {k: 'effort ' + v['effort'] for k, v in self.cfg['modes'].items()}
        if cmd == 'model':
            return {**{k: v['tag'] for k, v in self.models.items()},
                    **{k: 'cloud / ' + review.provider_model(self.cfg, k, self.mode) for k in CLOUD}}
        if cmd in ACTIONS:
            return dict(self.task_ids)
        return {}

    def home(self, width=84):
        data = self.call('status')
        gpu = data['resources_mib']
        inventory = data['registry']
        pending = sum(n for k, n in data['tasks'].items() if k in IDLE or k in
                      ('VERIFYING', 'RECOVERY_REQUIRED', 'RUNNING', 'CANCEL_REQUESTED'))
        info = f"{inventory.get('skill', 0)} skills    {len(TOOLS)} tools    {pending} open tasks"
        line = '-' * max(20, min(width - 2, 72))
        rows = ['VESSEL    /    OMEGA ' + data['core'], line,
                f'{self.route}    {self.mode}', gauge(gpu), info]
        if not self.cloud:
            why = resources.admission(gpu, self.cfg['resources'], self.model)
            if why:
                rows.extend(['', reason(why), ('Try /stats hello   or   /skills' if self.mode in ('offline', 'local') else 'Try /stats hello   or   /model codex')])
        rows.extend([line, 'Type a request or / for commands.   Tab completes.   /help'])
        if width < 62:
            rows = [r.replace('    ', '\n') if len(r) >= width else r for r in rows]
        return '\n'.join(part for row in rows for sub in row.split('\n')
                         for part in (textwrap.wrap(sub, max(12, width - 2)) or ['']))

    def select(self, cmd, selection):
        options = self.choices(cmd)
        if not selection:
            return '\n'.join(f"{'*' if getattr(self, cmd) == k else ' '} {k:<12} {v}"
                             for k, v in options.items()) + f'\nUse /{cmd} NAME'
        if selection not in options:
            raise Blocked(f'choose_{cmd}_from_list')
        if cmd == 'model' and selection in CLOUD and self.mode in ('local', 'offline'):
            raise Blocked('change_mode_before_cloud')
        if selection != getattr(self, cmd):
            setattr(self, cmd, selection)
            self.exchange = None
            if self.mode in ('local', 'offline') and self.cloud:
                self.model = 'gemma'
        return f'{self.route}    {self.mode}' + ('    Approval on each send' if self.cloud else '')

    def catalog(self, query):
        data = self.call('skills', refresh=False, type=None, find=query)
        matches = data['matches']
        lines = [f"{data['entries']} entries / {data['distinct_documents']} distinct SKILL.md files",
                 '    '.join(f'{k} {n}' for k, n in data['by_source'].items()),
                 f'{len(matches)} matches    Metadata only']
        for g in matches[:12]:
            flags = ', '.join(g['flags'])
            lines.append(f"  {', '.join(g['names'])}   /   {', '.join(g['sources'])}"
                         + (f'   [{flags}]' if flags else '')
                         + (f"   x{g['copies']}" if g['copies'] > 1 else ''))
        if len(matches) > 12:
            lines.append('Narrow the list with /skills WORD or /skills SOURCE WORD.')
        return '\n'.join(lines)

    def remember(self, data):
        self.last = data['id']
        item = (self.last[:8], data['status'])
        self.task_ids = [item] + [t for t in self.task_ids if t[0] != item[0]][:19]
        status = data['status']
        lines = [f"{self.last[:8]}    {status}    {data['spent_ms']/1000:.2f}s"]
        if 'output' in data:
            lines += ['', data['output'], '']
            self.shown[data['id']] = data.get('artifact_sha256')
            if data.get('flagged_sensitive'):
                lines.append('Careful: this answer looks like it contains a password or key.')
        if data['last']:
            why = json.loads(data['last'][0]['payload_json']).get('reason')
            if why and status != 'COMPLETED':
                lines.append(reason(why))
        if status == 'VERIFYING':
            lines.append(f'Review above.   /accept {item[0]}   or   /cancel {item[0]}')
        elif status == 'RECOVERY_REQUIRED':
            lines.append('Effects uncertain. Check /events and the recovery guide before continuing.')
        elif status in IDLE:
            lines.append(f'When ready, use /resume {item[0]}.')
        return '\n'.join(lines)

    def submit(self, cmd, text):
        if not text.strip():
            raise Blocked('provide_text_after_command')
        if text == '-':
            raise Blocked('stdin_marker_reserved')
        if looks_sensitive(text):
            raise Blocked('sensitive_input')
        tool = cmd if cmd in TOOLS else None
        cloud = self.cloud and not tool
        prompt = text
        if cmd == 'follow':
            if not self.exchange:
                raise Blocked('no_exchange_on_this_route')
            key, question, answer = self.exchange
            if self.call('inspect', id=key)['status'] != 'COMPLETED':
                raise Blocked('review_and_accept_previous_answer_first')
            prompt = f'Previous question:\n{question}\nPrevious answer:\n{answer}\nNew request:\n{text}'
        if cloud:
            if cmd == 'enqueue':
                raise Blocked('queue_local_requests_only')
            if cmd == 'plan':
                provider = next(p for p in self.call('providers', revalidated=None) if p['adapter'] == self.model)
                state = provider['block'] or ('installed' if provider['installed'] else 'missing')
                return (f'{self.route}    {state}    Quota unknown\n'
                        'Requires a public request, included usage and disabled overages. Nothing sent.')
            note = ' including one prior exchange' if cmd == 'follow' else ''
            if not self.confirm(f'Send {len(prompt.encode())} bytes{note} to {self.route}?\n'
                                'Confirm all text is public, usage is included and overages are off.'):
                raise Blocked('cloud_send_declined')
        spec = dict(prompt=prompt, mode=self.mode, model='gemma' if self.cloud else self.model,
                    provider='auto' if tool else self.model if cloud else 'llamacpp',
                    classification='public' if cloud else 'general', tool=tool,
                    included=[self.model] if cloud else [], shared_ollama=False, expect='text')
        if cmd == 'enqueue':
            # A queued prompt must fit the same local context budget on resume.
            from omega.adapters import base
            base.build('llamacpp', spec, self.cfg, prompt)
        if not tool and cmd != 'enqueue':
            preview = self.call('run', **spec, dry_run=True, enqueue=False)
            entry = preview['candidates'][0]
            why = entry['blocked']
            if not cloud and not why:
                # Use Core's actual prompt budget, including its instruction prefix.
                from omega.adapters import base
                try:
                    base.build('llamacpp', spec, self.cfg, prompt)
                except Blocked as exc:
                    why = str(exc)
            if cmd == 'plan' or why:
                return (f"{self.route}    {self.mode}\n" + (reason(why) if why else 'Ready at this check')
                        + ('\n' + gauge(preview['gpu']) if not cloud else '')
                        + '\nNo task created. No inference.')
        result = self.call('run', **spec, dry_run=False, enqueue=cmd == 'enqueue')
        if not tool and cmd != 'enqueue':
            self.exchange = (result['id'], text, result['output']) if result['status'] == 'VERIFYING' else None
        return self.remember(result)

    def action(self, cmd, key):
        key = key or self.last
        if not key:
            raise Blocked('specify_task_id')
        info = self.call('inspect', id=key)
        key = info['id']
        if cmd in ('inspect', 'proof'):
            return review.describe(self.call('proof', id=key))
        if cmd == 'events':
            return '\n'.join(f"{e['sequence']:>3}   {e['event_type']}   {e['payload_json']}"
                             for e in reversed(self.call('events', id=key)))
        if cmd == 'result':
            data = self.call('result', id=key)
            self.shown[key] = data['artifact_sha256']
            return data['output']
        if cmd == 'resume':
            spec = info['policy']
            if spec['included'] or spec['shared_ollama']:
                raise Blocked('use_explicit_one_shot_resume_for_external_routes')
            if self.mode == 'offline' and spec['mode'] != 'offline' and not spec['tool']:
                raise Blocked('saved_mode_incompatible_with_offline')
            if not spec['tool'] and not self.confirm(f"Resume {key[:8]} using saved {spec['model']} / {spec['mode']}?"):
                raise Blocked('resume_declined')
            data = self.call('resume', id=key, included=[])
        elif cmd == 'accept':
            if info['status'] != 'VERIFYING':
                raise Blocked('no_pending_answer')
            if not self.confirm(f'Have you reviewed and accepted result {key[:8]}?'):
                raise Blocked('approval_declined')
            data = self.call('verify', id=key, accept=True, opened=self.shown.get(key))
        else:
            if not self.confirm(f"Cancel task {key[:8]} ({info['status']})?"):
                raise Blocked('cancel_declined')
            data = self.call('cancel', id=key)
        return self.remember(data)

    def handle(self, line):
        if not line.strip():
            return ''
        cmd, text = exact_split(line) if line.startswith('/') else ('ask', line)
        arg = text.strip()
        cmd = {'models': 'model', 'modes': 'mode', 'quit': 'exit', 'inbox': 'board', '?': 'help'}.get(cmd, cmd)
        if cmd in ('', 'help') and arg.lower() != 'all':
            return ('Start     /stats hello    /plan TEXT    /model    /mode\n'
                    'Discover  /agents    /skills WORD    /map SYMBOL    /tools\n'
                    'Review    /board    /result ID    /proof ID    /accept ID\n'
                    'Manage    /queue    /resume ID    /cancel ID    /new    /exit\n'
                    'Alt+Enter adds a line. /follow TEXT uses one accepted exchange.\n'
                    'Use /help all for every command. Use general data only.')
        if cmd in ('', 'help'):
            return ('Enter sends    Alt+Enter adds a line    Ctrl+R searches    Ctrl+D exits\n'
                    'Each message stands alone. /follow TEXT adds one accepted exchange.\n'
                    'Actions use an ID or the last task you ran or changed. General data only.\n\n'
                    + '\n'.join(f'/{k:<13} {v}' for k, v in COMMANDS.items()))
        if cmd in ('exit', 'new', 'status', 'gpu', 'tools', 'tasks', 'queue', 'agents') and arg:
            raise Blocked('unexpected_arguments')
        if cmd == 'exit':
            return None
        if cmd == 'new':
            self.last = self.exchange = None
            self.task_ids = []
            return 'Fresh context. Saved tasks remain in the journal.'
        if cmd in ('model', 'mode'):
            return self.select(cmd, arg.lower())
        if cmd == 'board':
            if arg:
                raise Blocked('unexpected_arguments')
            rows = self.call('board')
            self.task_ids = [(r['id'][:8], r['status']) for r in rows]
            return '\n'.join(f"{r['id'][:8]}   {r['route']:<15} {r['status']:<18} {r['next']}"
                             for r in rows) or 'No tasks yet. Try /stats hello.'
        if cmd in ('tasks', 'queue'):
            rows = self.call(cmd)
            self.task_ids = [(r['id'][:8], r['status']) for r in rows]
            return '\n'.join(f"{r['id'][:8]}   {r['status']:<20} {r['mode']:<10} {r['updated_at'][:19]} UTC"
                             for r in rows) or 'No tasks here.'
        if cmd in ACTIONS:
            return self.action(cmd, arg)
        if cmd == 'status':
            return cli.human_status(self.call('status'))
        if cmd == 'gpu':
            return gauge(self.call('gpu'))
        if cmd == 'map':
            info = self.call('map', query=arg)
            return ((info['map'] or 'No matching public symbols.') +
                    f"\nSymbols @ line    {info['omitted_symbols']} omitted    {info['skipped_files']} files skipped")
        if cmd == 'agents':
            lines = ['Interface    Scope                         Accepted / measured']
            for p in self.call('agents'):
                state = 'missing' if not p['installed'] else p['block'] or p['scope']
                score = f"{p['accepted']}/{p['measurements']}" if p['measurements'] else 'untested'
                lines.append(f"{p['name']:<13}{state.replace('_', ' '):<30}{score}")
            return '\n'.join(lines + ['Counts include unscored attempts. Live quotas are unknown.'])
        if cmd == 'skills':
            return self.catalog(arg)
        if cmd == 'tools':
            return '\n'.join(f'/{k:<14} {COMMANDS[k]}' for k in TOOLS)
        if cmd in TOOLS or cmd in ('ask', 'follow', 'enqueue', 'plan'):
            return self.submit(cmd, text)
        raise Blocked('unknown_command_try_help')


def launch(root, cfg, db, preview=False):
    session = Session(root, cfg, db)
    if preview:
        print(clean(session.home(shutil.get_terminal_size().columns)))
        return 0
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise Blocked('interactive_terminal_required_or_use_shell_--preview')
    library = root / '.vessel-lib'
    if not (library / 'prompt_toolkit').is_dir():
        raise Blocked('missing_vessel_editor_see_docs_VESSEL')
    sys.path.insert(0, str(library))
    try:
        from omega.vessel_editor import interact
    except ImportError:
        raise Blocked('missing_vessel_editor_see_docs_VESSEL') from None
    return interact(session)
