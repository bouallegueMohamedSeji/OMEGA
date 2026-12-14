"""omega code: the terminal front end. Streams answers, asks before risky actions, /undo after any turn."""
import os, shutil, sys, sqlite3
from pathlib import Path
from omega.types import Blocked
from omega.code.broker import MODES, MODE_HELP
from omega.code.engines import LABELS
from omega.code.events import Text, Thought, ToolCall, ToolUpdate, Diff, Approval, Usage, Notice, TurnEnd

DIM, BOLD, RED, GREEN, YELLOW, CYAN, RESET = '\x1b[2m', '\x1b[1m', '\x1b[31m', '\x1b[32m', '\x1b[33m', '\x1b[36m', '\x1b[0m'
ICONS = {'read': '·', 'search': '·', 'edit': '✎', 'delete': '✗', 'move': '→', 'execute': '$', 'fetch': '⇣', 'think': '…', 'other': '•'}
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

  /mode [read|ask|auto|edit|full]   who decides before edits and commands (now: {mode})
  /engine [auto|claude|codex|agy]   pick the agent (now: {engine})
  /undo        put files back as they were before the last turn
  /diff        what changed this session
  /sessions    recent sessions in this folder      /resume ID   pick one up again
  /new         start fresh                         /quit        leave (Ctrl+D also works)'''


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


class Screen:
    def __init__(self, conductor, out=print, ask=key):
        self.c, self.out, self.ask = conductor, out, ask
        self.thinking = False

    def status(self):
        c = self.c
        engine = c.engine.name if c.engine else c.choice
        quota = c.quota.get(engine)
        bits = [f'{BOLD}{LABELS.get(engine, engine)}{RESET}', f'mode {c.mode}', Path(c.cwd).name]
        if quota:
            bits.append((RED if quota.used >= 0.9 else DIM) + f'{round(quota.used * 100)}% of window used' + RESET)
        return DIM + ' · '.join(bits) + RESET

    def approval(self, ev):
        where = ', '.join(ev.paths) or ''
        detail = ev.command or where or ev.title
        self.out(f'\n{YELLOW}? {ICONS.get(ev.kind, "•")} {ev.title}{RESET}')
        if detail and detail != ev.title:
            self.out(f'  {detail}')
        ch = self.ask(f'  {BOLD}y{RESET} yes  {BOLD}a{RESET} always here  {BOLD}n{RESET} no  {BOLD}N{RESET} never here  >',
                      'ynaN')
        return {'y': 'once', 'a': 'always', 'n': 'reject', 'N': 'reject_always'}[ch]

    def show(self, ev):
        if isinstance(ev, Text):
            if self.thinking:
                self.out('')
                self.thinking = False
            self.out(ev.delta, end='', flush=True)
        elif isinstance(ev, Thought):
            if not self.thinking:
                self.out(DIM + '  thinking…' + RESET)
                self.thinking = True
        elif isinstance(ev, ToolCall):
            self.out(f'\n{CYAN}{ICONS.get(ev.kind, "•")} {ev.title}{RESET}' + (f' {DIM}{ev.command}{RESET}' if ev.command and ev.command != ev.title else ''))
        elif isinstance(ev, ToolUpdate) and ev.status == 'failed':
            self.out(f'{RED}  failed{RESET} {DIM}{ev.output[-300:]}{RESET}')
        elif isinstance(ev, Diff):
            self.out(f'{DIM}  {ev.path}: {len(ev.old.splitlines())} → {len(ev.new.splitlines())} lines{RESET}')
        elif isinstance(ev, Notice):
            self.out(f'\n{YELLOW}! {NOTICES.get(ev.code, ev.code)}{RESET}' + (f' {DIM}{ev.detail}{RESET}' if ev.detail else ''))
        elif isinstance(ev, TurnEnd):
            self.out('')
            if ev.status != 'done' or ev.reason:
                self.out(YELLOW + ENDS.get(ev.reason, f'Turn {ev.status}' + (f': {ev.reason}' if ev.reason else '')) + RESET)
            if ev.status == 'interrupted':
                self.out(DIM + 'Stopped. /undo puts files back as they were before this turn.' + RESET)

    def turn(self, text):
        # Ctrl+C while the agent works is handled inside the engine (stop, then drain); this catch covers
        # a Ctrl+C that lands while Omega itself is printing.
        events = self.c.run(text)
        try:
            for ev in events:
                if isinstance(ev, Approval):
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
            self.out(f'\n{YELLOW}{ENDS["abandoned"]}{RESET}')

    def retrust(self):
        self.out(f'{YELLOW}An agent start-up file in this folder changed since you trusted it.{RESET}')
        return confirm_trust(self.c, self.ask, self.out)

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
            self.out(f'Resumed {c.resume(arg)[:8]}.')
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


def editor(root):
    """prompt_toolkit from Vessel's private library when present; plain input() otherwise."""
    lib = Path(root) / '.vessel-lib'
    if (lib / 'prompt_toolkit').is_dir():
        sys.path.insert(0, str(lib))
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.history import FileHistory
            from prompt_toolkit.key_binding import KeyBindings
            keys = KeyBindings()

            @keys.add('escape', 'enter')
            def _(event):
                event.current_buffer.insert_text('\n')

            session = PromptSession(history=FileHistory(str(Path(root) / 'state' / 'code_history')), key_bindings=keys,
                                    multiline=False)
            return lambda: session.prompt('› ')
        except ImportError:
            pass
    return lambda: input('› ')


def launch(root, cfg, db, cwd=None, engine=None, mode=None, prompt=None):
    from omega.code.session import Conductor
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise Blocked('interactive_terminal_required')
    ansi()
    c = Conductor(root, cfg, db, cwd or os.getcwd(), engine=engine, mode=mode)
    screen = Screen(c)
    width = shutil.get_terminal_size().columns
    print(f'{BOLD}omega code{RESET}  {DIM}{c.cwd}{RESET}')
    if not c.trusted() and not confirm_trust(c, key):
        return 2 if c.warnings()[:1] == ['this folder is protected'] else 0
    print(screen.status())
    print(DIM + '/help for commands · /mode auto lets routine work run · Ctrl+C stops a turn' + RESET)
    read = editor(root)
    try:
        if prompt:
            screen.handle(prompt)
        while True:
            try:
                line = read()
            except KeyboardInterrupt:
                continue
            except EOFError:
                break
            if not screen.handle(line):
                break
            print(screen.status())
    finally:
        c.close()
    return 0
