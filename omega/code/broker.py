"""Approval broker: answers engine permission requests from mode, hard-deny paths and saved rules.

Order: hard deny (protected paths and words; Omega and git internals) > control files always ask >
saved rules (deny if any path matches, allow only if every path matches) > mode default.
Command checks are best effort: a command can always disguise what it touches, so only `full` runs
unrecognised commands without asking.
"""
import fnmatch, glob, json, os, re, shlex, tomllib
from pathlib import Path

MODES = ('read', 'ask', 'auto', 'edit', 'full')
MODE_HELP = {
    'read': 'Reads only. Edits and commands are refused.',
    'ask': 'Reads freely; asks before every edit and command.',
    'auto': 'Edits in this folder and routine commands run; risky actions ask.',
    'edit': 'Edits in this folder run; every command asks.',
    'full': 'Everything runs without asking, except protected folders.',
}
EDITS = ('edit', 'delete', 'move')
NEVER_EDIT = ('.omega', '.git')  # Omega's rules and git internals: agents use commands, never direct edits
ALWAYS_ASK = ('.claude', '.codex', '.gemini', '.vscode', '.mcp.json')  # these make engines run code on start
# A routine command is one plain program call: no chaining, redirection, subexpressions or variables.
META = re.compile(r'[\r\n(){}\[\]@%^$`;&|<>!]')
FORBIDDEN_ARGS = ('--output', '--ext-diff', '--textconv', '--pre', '--exec', '--open-files-in-pager', '-o', '/o')
LISTING = {'ls', 'dir', 'pwd', 'cat', 'type', 'head', 'tail', 'wc', 'echo', 'where', 'tree', 'findstr', 'grep', 'rg',
           'get-childitem', 'gci', 'get-content', 'gc', 'get-location', 'select-string', 'test-path', 'resolve-path',
           'measure-object'}
SUBCOMMANDS = {'git': {'status', 'diff', 'log', 'show', 'rev-parse', 'ls-files', 'blame'},
               'cargo': {'build', 'test', 'check', 'clippy'}, 'go': {'build', 'test', 'vet'}, 'dotnet': {'build', 'test'},
               'npm': {'test'}, 'pnpm': {'test'}, 'yarn': {'test'}, 'bun': {'test'}}
RUN_SCRIPTS = {'test', 'build', 'lint', 'typecheck', 'check'}
PY_MODULES = {'pytest', 'unittest', 'py_compile', 'mypy', 'ruff'}
TOOLS = {'pytest', 'mypy', 'tsc', 'eslint'}


def expand(text):
    """Home and environment spellings expanded, so ~ and %USERPROFILE% cannot hide a protected path."""
    text = re.sub(r'(?i)\$env:(\w+)', r'${\1}', text)
    home = os.path.expanduser('~').replace('\\', '/')
    text = re.sub(r'(?<![\w.~])~(?=[\\/]|$|\s)', lambda m: home, text)
    return os.path.expandvars(text)


def norm(path, cwd):
    s = expand(str(path).strip().strip('"\''))
    if re.match(r'^[/\\][A-Za-z]:[/\\]', s):
        s = s[1:]  # file-URL form /C:/...
    s = re.sub(r'^(?:\\\\|//)(?:\?|\.)[\\/](?=[A-Za-z]:)', '', s)
    s = re.sub(r'(?i)^(?:\\\\|//)(?:localhost|127\.0\.0\.1)[\\/]([A-Za-z])\$', r'\1:', s)
    p = Path(s)
    if not p.is_absolute():
        p = Path(cwd) / p
    return os.path.normcase(os.path.realpath(p))  # realpath also turns 8.3 short names and junctions into real names


def load_rules(cwd):
    f = Path(cwd) / '.omega' / 'rules.toml'
    if not f.is_file():
        return []
    try:
        return [r for r in tomllib.loads(f.read_text(encoding='utf-8')).get('rule', [])
                if r.get('decision') in ('allow', 'deny') and isinstance(r.get('pattern'), str)]
    except (OSError, ValueError):
        return []


def save_rule(cwd, rule):
    folder = Path(cwd) / '.omega'
    folder.mkdir(exist_ok=True)
    body = ''.join(f'{k} = {json.dumps(v)}\n' for k, v in rule.items())  # JSON strings are valid TOML strings
    with open(folder / 'rules.toml', 'a', encoding='utf-8') as f:
        f.write('\n[[rule]]\n' + body)


class Broker:
    def __init__(self, cwd, mode='ask', protected_paths=(), protected_terms=()):
        self.cwd = norm(cwd, cwd)
        self.mode = mode
        self.paths = [norm(p, self.cwd) for p in protected_paths]
        self.leaves = sorted({os.path.basename(p) for p in self.paths if os.path.basename(p).startswith('.')})
        self.terms = [t.lower() for t in protected_terms]
        self.rules = load_rules(cwd)

    def protected(self, text):
        """The hard-deny reason for a normalised path or command text, or None."""
        low = os.path.normcase(text)
        for p in self.paths:
            if p in low or p.replace('\\', '/') in low:
                return 'protected folder'
        for leaf in self.leaves:
            if re.search(r'(?<![\w.])' + re.escape(leaf) + r'(?![\w])', low):
                return 'protected folder'
        for t in self.terms:
            if re.search(r'(?<![a-z0-9])' + re.escape(t) + r'(?![a-z0-9])', low):
                return f'protected name "{t}"'
        return None

    def tokens(self, command):
        try:
            return [t.strip('"\'') for t in shlex.split(command, posix=False)]
        except ValueError:
            return None

    def command_protected(self, command):
        expanded = expand(command)
        why = self.protected(command) or self.protected(expanded)
        for tok in self.tokens(expanded) or expanded.split():
            if why:
                break
            if re.search(r'[\\/~:]|^\.', tok):
                why = self.protected(norm(tok, self.cwd))
        return why

    def inside(self, path):
        p = norm(path, self.cwd)
        return p == self.cwd or p.startswith(self.cwd.rstrip(os.sep) + os.sep)

    def routine(self, command):
        if META.search(command):
            return False
        tokens = self.tokens(command)
        if not tokens:
            return False
        for tok in tokens[1:]:
            if tok.lower().startswith(FORBIDDEN_ARGS) or tok.startswith('~') or '..' in tok:
                return False
            if re.match(r'^(?:[A-Za-z]:|[\\/])', tok) and not self.inside(tok):
                return False
        prog = re.sub(r'(?i)\.(exe|cmd|bat)$', '', os.path.basename(tokens[0])).lower()
        args = [t.lower() for t in tokens[1:]]
        if prog in LISTING or prog in TOOLS:
            return True
        if prog == 'ruff':
            return args[:1] == ['check']
        if prog in ('python', 'py', 'python3'):
            return len(args) >= 2 and args[0] == '-m' and args[1] in PY_MODULES
        if prog in ('npm', 'pnpm', 'yarn', 'bun') and args[:1] == ['run']:
            return len(args) >= 2 and args[1] in RUN_SCRIPTS
        if prog in ('node', 'deno'):
            return args == ['--version']
        return bool(args) and args[0] in SUBCOMMANDS.get(prog, ())

    def control(self, kind, paths):
        if kind not in EDITS:
            return None
        for p in paths:
            parts = norm(p, self.cwd).split(os.sep)
            if any(x in NEVER_EDIT for x in parts):
                return 'deny', 'Omega rules and git internals are not edited directly'
            if any(x in ALWAYS_ASK for x in parts):
                return 'ask', 'this file can make an agent run code when it starts'
        return None

    def rule(self, kind, paths, command):
        verdict = None
        for r in self.rules:
            if r.get('kind', kind) not in (kind, '*'):
                continue
            if kind == 'execute':
                hits = [command.strip() == r['pattern']] if command else []
            else:
                hits = [fnmatch.fnmatch(norm(p, self.cwd), os.path.normcase(r['pattern'])) for p in paths]
            if not hits:
                continue
            if r['decision'] == 'deny' and any(hits):
                return 'deny'
            if r['decision'] == 'allow' and all(hits):
                verdict = 'allow'
        return verdict

    def decide(self, kind, paths=(), command=''):
        """('allow'|'deny'|'ask', reason)."""
        for p in paths:
            why = self.protected(norm(p, self.cwd)) or self.protected(str(p))
            if why:
                return 'deny', why
        why = command and self.command_protected(command)
        if why:
            return 'deny', why
        special = self.control(kind, paths)
        if special:
            return special
        verdict = self.rule(kind, paths, command)
        if verdict:
            return verdict, 'saved rule'
        if kind in ('read', 'search', 'think'):
            return 'allow', 'reading'
        if self.mode == 'read':
            return 'deny', 'read-only mode'
        if self.mode == 'full':
            return 'allow', 'full mode'
        outside = [p for p in paths if not self.inside(p)]
        if kind in ('edit', 'move') and self.mode in ('auto', 'edit') and paths and not outside:
            return 'allow', 'edit inside this folder'
        if kind == 'execute' and self.mode == 'auto' and self.routine(command):
            return 'allow', 'routine command'
        if outside:
            return 'ask', 'outside this folder'
        return 'ask', MODE_HELP[self.mode]

    def remember(self, kind, paths, command, decision):
        """'Always' answers become a saved rule for this folder: the exact command, or the files' folders."""
        if kind == 'execute':
            rules = [{'kind': kind, 'pattern': command.strip(), 'decision': decision}] if command.strip() else []
        else:
            folders = sorted({os.path.dirname(norm(p, self.cwd)) for p in paths})
            rules = [{'kind': kind, 'pattern': os.path.join(glob.escape(f), '*'), 'decision': decision} for f in folders]
        for r in rules:
            save_rule(self.cwd, r)
            self.rules.append(r)
