"""omega code: the terminal front end. Streams answers, asks before risky actions, /undo after any turn."""
import os, re, sys, sqlite3
from pathlib import Path
from omega.types import Blocked
from omega.code.broker import MODES, MODE_HELP
from omega.code.engines import LABELS
from omega.code.events import Text, Thought, ToolCall, ToolUpdate, Diff, Approval, Notice, TurnEnd

DIM, BOLD, RED, GREEN, YELLOW, CYAN, RESET = '\x1b[2m', '\x1b[1m', '\x1b[31m', '\x1b[32m', '\x1b[33m', '\x1b[36m', '\x1b[0m'
ICONS = {'read': '·', 'search': '·', 'edit': '✎', 'delete': '✗', 'move': '→', 'execute': '$', 'fetch': '⇣', 'think': '…', 'other': '•'}
CYCLE = ('ask', 'auto', 'edit', 'read')  # Shift+Tab; full is only ever chosen by name
COMMANDS = ('/help', '/mode', '/engine', '/undo', '/diff', '/sessions', '/resume', '/new', '/quit')
NOTICES = {
    'denied': 'Refused',
    'stopping': 'Stopping… (Ctrl+C again to abandon the turn)',
    'protected_action_stopped': 'Stopped: the agent reached for a protected file',
    'loop_stopped': 'Stopped: the agent repeated the same step',
    'acted_without_asking': 'Note: this ran without asking you',
    'engine_edits_without_asking': 'Gemini edits files without asking first. Omega flags each edit; /undo reverts the turn. Use /engine claude to approve edits before they happen.',
    'engine_protocol_error': 'The engine sent something unreadable; skipped it',
    'codex_limited_install': 'This Codex install cannot run commands. Install the full Codex CLI to give it a shell.',
}
ENDS = {
    'QUOTA_EXHAUSTED': 'This engine is out of quota. Omega moves to the next engine on your next message.',
    'RATE_LIMITED': 'This engine is rate limited. Omega moves to the next engine on your next message.',
    'AUTH_REQUIRED': 'This engine needs you to sign in again (run it once on its own).',
    'no_credential': 'This engine needs you to sign in again (run it once on its own).',
    'turn_time_limit': 'The turn hit its time limit and was stopped.',
    'engine_silent': 'The engine went silent for 5 minutes, so the turn was ended.',
    'engine_exited': 'The engine closed. Your next message starts it again.',
    'abandoned': 'Turn abandoned. The agent restarts with this conversation on your next message.',
}
HELP = '''Type what you want done. Enter sends, Alt+Enter (or Esc then Enter) adds a line. Ctrl+C stops a turn.
Shift+Tab switches mode (ask → auto → edit → read). Tab completes commands.

  !command     run a command yourself; the agent sees its output on your next message
  /mode [read|ask|auto|edit|full]   who decides before edits and commands (now: {mode})
  /engine [auto|claude|codex|agy]   pick the agent (now: {engine})
  /undo        put back the files the last turn changed (shows them first)
  /diff        what changed this session
  /sessions    recent sessions here      /resume [ID]   pick one up (no ID: the latest)
  /new         start fresh               /quit          leave (Ctrl+D also works)'''


def ansi():
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, mode.value | 0x0004)
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except (AttributeError, ValueError):
        pass


def key(prompt, allowed):
    """One keypress from allowed; Enter picks the first."""
    print(prompt, end=' ', flush=True)
    while True:
        if os.name == 'nt':
            import msvcrt
            ch = msvcrt.getwch()
            if ch == '\x03':
                raise KeyboardInterrupt
        else:
            ch = (sys.stdin.readline() or '\n')[0]
        ch = allowed[0] if ch in '\r\n' else ch
        if ch in allowed:
            print(ch)
            return ch


def inline(s):
    s = re.sub(r'\[([^\]]+)\]\(file:///[^)]+\)', r'\1', s)  # local file links: the name says enough
    s = re.sub(r'\[([^\]]+)\]\((https?://[^)]+)\)', r'\1 ' + DIM + r'(\2)' + RESET, s)
    s = re.sub(r'`([^`]+)`', CYAN + r'\1' + RESET, s)
    return re.sub(r'\*\*([^*]+)\*\*', BOLD + r'\1' + RESET, s)


class Markdown:
    """Renders streamed markdown a line at a time: headings, lists, quotes, code blocks, `code`, **bold**, links."""
    def __init__(self, out):
        self.out, self.buf, self.fence = out, '', False

    def feed(self, text):
        self.buf += text
        *lines, self.buf = self.buf.split('\n')
        for line in lines:
            self.out(self.line(line))

    def flush(self):
        if self.buf:
            self.out(self.line(self.buf))
            self.buf = ''

    def line(self, s):
        if s.lstrip().startswith('```'):
            self.fence = not self.fence
            return DIM + ('┌ ' + s.strip('`').strip() if self.fence else '└') + RESET
        if self.fence:
            return DIM + '│ ' + RESET + CYAN + s + RESET
        heading = re.match(r'\s*#{1,6}\s+(.*)', s)
        if heading:
            return BOLD + inline(heading.group(1)) + RESET
        s = re.sub(r'^(\s*)[-*+]\s+', r'\1• ', s)
        s = re.sub(r'^>\s?', DIM + '│ ' + RESET, s)
        return inline(s)


def colour_diff(preview):
    for line in preview.splitlines():
        colour = GREEN if line.startswith('+') else RED if line.startswith('-') else DIM
        yield '    ' + colour + line + RESET


class Screen:
    def __init__(self, conductor, out=print, ask=key):
        self.c, self.out, self.ask = conductor, out, ask
        self.thinking = False
        self.md = Markdown(self.out)

    def status(self):
        c = self.c
        engine = c.engine.name if c.engine else c.choice
        quota = c.quota.get(engine)
        bits = [f'{BOLD}{LABELS.get(engine, engine)}{RESET}{DIM}', f'mode {BOLD}{c.mode}{RESET}{DIM}', Path(c.cwd).name]
        if quota:
            bits.append((RED if quota.used >= 0.9 else '') + f'{round(quota.used * 100)}% of window used' + RESET + DIM)
        return DIM + ' · '.join(bits) + RESET

    def footer(self):
        s = self.c.summary
        if not s:
            return
        bits = [f'{s["seconds"]:.1f}s']
        if s['files'] and s['files'][0]:
            files, added, removed = s['files']
            bits.append(f'{files} file{"s" * (files != 1)} changed {GREEN}+{added}{RESET}{DIM} {RED}−{removed}{RESET}{DIM}')
        if s['input'] or s['output']:
            bits.append(f'{(s["input"] + s["output"]) / 1000:.1f}k tokens')
        if s['cost']:
            bits.append(f'${s["cost"]:.2f}')
        self.out(DIM + '✓ ' + ' · '.join(bits) + RESET)

    def approval(self, ev):
        detail = ev.command or ', '.join(ev.paths) or ''
        self.out(f'{YELLOW}? {ICONS.get(ev.kind, "•")} {ev.title}{RESET}')
        if detail and detail != ev.title:
            self.out(f'  {detail}')
        for line in colour_diff(ev.preview):
            self.out(line)
        ch = self.ask(f'  {BOLD}y{RESET} yes  {BOLD}a{RESET} always here  {BOLD}n{RESET} no  {BOLD}N{RESET} never here  >',
                      'ynaN')
        return {'y': 'once', 'a': 'always', 'n': 'reject', 'N': 'reject_always'}[ch]

    def show(self, ev):
        if isinstance(ev, Text):
            if self.thinking:
                self.thinking = False
            self.md.feed(ev.delta)
            return
        if isinstance(ev, Thought):
            if not self.thinking:
                self.md.flush()
                self.out(DIM + '  thinking…' + RESET)
                self.thinking = True
            return
        self.md.flush()
        if isinstance(ev, ToolCall):
            extra = f' {DIM}{ev.command}{RESET}' if ev.command and ev.command != ev.title else ''
            self.out(f'{CYAN}{ICONS.get(ev.kind, "•")} {ev.title}{RESET}' + extra)
        elif isinstance(ev, ToolUpdate) and ev.status == 'failed':
            self.out(f'{RED}  failed{RESET} {DIM}{ev.output[-300:]}{RESET}')
        elif isinstance(ev, Diff):
            self.out(f'{DIM}  {ev.path}: {len(ev.old.splitlines())} → {len(ev.new.splitlines())} lines{RESET}')
        elif isinstance(ev, Notice):
            self.out(f'{YELLOW}! {NOTICES.get(ev.code, ev.code)}{RESET}' + (f' {DIM}{ev.detail}{RESET}' if ev.detail else ''))
        elif isinstance(ev, TurnEnd):
            if ev.status != 'done' or ev.reason:
                self.out(YELLOW + ENDS.get(ev.reason, f'Turn {ev.status}' + (f': {ev.reason}' if ev.reason else '')) + RESET)
            if ev.status == 'interrupted':
                self.out(DIM + 'Stopped. /undo puts back the files this turn changed.' + RESET)

    def turn(self, text):
        # Ctrl+C while the agent works is handled inside the engine (stop, then drain); this catch covers
        # a Ctrl+C that lands while Omega itself is printing.
        self.c.summary = None
        events = self.c.run(text)
        try:
            for ev in events:
                if isinstance(ev, Approval):
                    self.md.flush()
                    try:
                        choice = self.approval(ev)
                    except KeyboardInterrupt:
                        self.c.reply(ev, 'reject')
                        self.c.interrupt()
                        continue
                    self.c.reply(ev, choice)
                    continue
                self.show(ev)
        except KeyboardInterrupt:
            events.close()
            self.out(f'{YELLOW}{ENDS["abandoned"]}{RESET}')
        finally:
            self.md.flush()
            self.md.fence = False
        self.footer()

    def retrust(self):
        self.out(f'{YELLOW}An agent start-up file in this folder changed since you trusted it.{RESET}')
        return confirm_trust(self.c, self.ask, self.out)

    def cycle(self):
        c = self.c
        c.set_mode(CYCLE[(CYCLE.index(c.mode) + 1) % len(CYCLE)] if c.mode in CYCLE else 'ask')

    def bang(self, command):
        code, out = self.c.shell(command)
        rows = out.splitlines()
        for row in rows[-40:]:
            self.out(DIM + row + RESET)
        self.out(DIM + f'(exit {code} · the agent sees this on your next message)' + RESET)

    def command(self, line):
        """Returns False to quit."""
        name, _, arg = line[1:].partition(' ')
        arg = arg.strip()
        c = self.c
        if name in ('quit', 'exit', 'q'):
            return False
        if name == 'help':
            self.out(HELP.format(mode=c.mode, engine=c.choice))
        elif name == 'mode':
            if arg:
                c.set_mode(arg)
            for m in MODES:
                self.out(('▸ ' if m == c.mode else '  ') + f'{m:5} {DIM}{MODE_HELP[m]}{RESET}')
        elif name == 'engine':
            if arg:
                c.switch(arg)
            for name_, block in c.available():
                self.out(f'  {LABELS.get(name_, name_):7} {DIM}{block or "ready"}{RESET}')
            self.out(f'Now: {c.choice}')
        elif name == 'undo':
            restore, kept = c.undo_plan()
            if not restore and not kept:
                self.out('The last turn changed no files.')
                c.undo()
                return True
            for f in restore[:20]:
                self.out(f'  {f}')
            for f in kept[:20]:
                self.out(f'  {DIM}{f} (changed again since; kept){RESET}')
            if restore and self.ask(f'Put back {len(restore)} file(s) as they were before the last turn? {BOLD}y{RESET}/{BOLD}n{RESET} >', 'ny') == 'y':
                restore, kept = c.undo()
                self.out(f'{GREEN}Put back {len(restore)} file(s).{RESET}')
        elif name == 'diff':
            self.out(c.diff() or 'No changes this session.')
        elif name == 'sessions':
            for s in c.sessions():
                self.out(f'  {s["id"][:8]}  {LABELS.get(s["engine"], s["engine"]):7} {s["turns"]:3} turns  {DIM}{s["updated"]}{RESET}')
        elif name == 'resume':
            self.out(f'Resumed {c.resume(arg or c.latest())[:8]}.')
        elif name == 'new':
            c.new()
            self.out('New session.')
        else:
            self.out('Unknown command. /help lists them.')
        return True

    def handle(self, line):
        line = line.strip()
        if not line:
            return True
        try:
            if line.startswith('/'):
                return self.command(line)
            if line.startswith('!'):
                if line[1:].strip():
                    self.bang(line[1:].strip())
                return True
            try:
                self.turn(line)
            except Blocked as exc:
                if str(exc) != 'folder_not_trusted' or not self.retrust():
                    raise
                self.turn(line)
        except Blocked as exc:
            self.out(f'{YELLOW}{blocked_text(str(exc))}{RESET}')
        except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
            self.out(f'{RED}{type(exc).__name__}: {exc}{RESET}' if str(exc) else f'{RED}{type(exc).__name__}{RESET}')
        return True


def confirm_trust(c, ask, out=print):
    """Show what can run code here and ask; True when trusted."""
    warn = c.warnings()
    out('Agents here can read files in this folder and, when you allow it, edit them and run commands.')
    for w in warn:
        out(f'{YELLOW}  ! {w}{RESET}' + ('' if w.startswith('this folder') else f' {DIM}(it can make an agent run code when it starts){RESET}'))
    if 'this folder is protected' in warn or ask(f'Trust this folder? {BOLD}y{RESET}/{BOLD}n{RESET} >', 'ny') != 'y':
        return False
    c.trust()
    return True


def blocked_text(code):
    if code == 'unknown_mode':
        return 'Modes: ' + ', '.join(MODES)
    from omega.messages import M
    return M[code][0] if code in M else code


def completions(text):
    """Slash commands and their arguments for the text before the cursor."""
    if not text.startswith('/'):
        return []
    if ' ' not in text:
        return [c for c in COMMANDS if c.startswith(text)]
    name, _, arg = text.partition(' ')
    options = {'/mode': MODES, '/engine': ('auto', 'claude', 'codex', 'agy')}.get(name, ())
    return [o for o in options if o.startswith(arg)]


def editor(root, screen):
    """(read, has_toolbar): prompt_toolkit from Vessel's private library when present (status bar, Shift+Tab,
    completion); input() otherwise."""
    lib = Path(root) / '.vessel-lib'
    if (lib / 'prompt_toolkit').is_dir():
        sys.path.insert(0, str(lib))
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.completion import Completer, Completion
            from prompt_toolkit.formatted_text import ANSI
            from prompt_toolkit.history import FileHistory
            from prompt_toolkit.key_binding import KeyBindings
        except ImportError:
            return (lambda: input('› ')), False
        keys = KeyBindings()

        @keys.add('escape', 'enter')
        def _(event):
            event.current_buffer.insert_text('\n')

        @keys.add('s-tab')
        def _(event):
            screen.cycle()
            event.app.invalidate()

        class Slash(Completer):
            def get_completions(self, document, complete_event):
                text = document.text_before_cursor
                word = text.rpartition(' ')[2] if ' ' in text else text
                for option in completions(text):
                    yield Completion(option, start_position=-len(word))

        session = PromptSession(history=FileHistory(str(Path(root) / 'state' / 'code_history')), key_bindings=keys,
                                completer=Slash(), complete_while_typing=True,
                                bottom_toolbar=lambda: ANSI(' ' + screen.status() + DIM + '  ·  Shift+Tab mode · /help' + RESET))
        return (lambda: session.prompt('› ')), True
    return (lambda: input('› ')), False


def launch(root, cfg, db, cwd=None, engine=None, mode=None, prompt=None, resume=False):
    from omega.code.session import Conductor
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise Blocked('interactive_terminal_required')
    ansi()
    c = Conductor(root, cfg, db, cwd or os.getcwd(), engine=engine, mode=mode)
    screen = Screen(c)
    print(f'{BOLD}omega code{RESET}  {DIM}{c.cwd}{RESET}')
    if not c.trusted() and not confirm_trust(c, key):
        return 2 if c.warnings()[:1] == ['this folder is protected'] else 0
    read, toolbar = editor(root, screen)
    print(DIM + '/help for commands · Shift+Tab switches mode · !cmd runs a command · Ctrl+C stops a turn' + RESET)
    try:
        if resume:
            screen.handle('/resume')
        if prompt:
            screen.handle(prompt)
        while True:
            if not toolbar:
                print(screen.status())
            try:
                line = read()
            except KeyboardInterrupt:
                continue
            except EOFError:
                break
            if not screen.handle(line):
                break
    finally:
        c.close()
    return 0
