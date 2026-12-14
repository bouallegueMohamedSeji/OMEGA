"""Terminal presentation only. Imported lazily from the project-local editor bundle."""
import os
import secrets
import shutil
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager

from prompt_toolkit import PromptSession, print_formatted_text
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.filters import has_focus
from prompt_toolkit.enums import DEFAULT_BUFFER
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.output import ColorDepth
from prompt_toolkit.styles import Style
from omega.vessel import COMMANDS, Blocked, clean, looks_sensitive, reason

STYLE = Style.from_dict({
    'title': 'bold #5ad9c6',
    'mark': 'bold #f5ba74',
    'warn': '#ffad80',
    'muted': '#93a4b5',
    'body': '',
    'bottom-toolbar': 'noreverse bg:#192837 #b2c6da',
    'bottom-toolbar.route': 'bg:#214440 #a6f7dd bold',
    'bottom-toolbar.alert': 'bg:#543928 #ffd8a1 bold',
    'completion-menu.completion': 'bg:#1b2939 #d3e5ec',
    'completion-menu.completion.current': 'bg:#8ae0cc #101f25 bold',
    'completion-menu.meta.completion': 'bg:#1b2939 #a5b4c6',
    'completion-menu.meta.completion.current': 'bg:#29465a #e5fcff',
    'scrollbar.background': 'bg:#25384c',
    'scrollbar.button': 'bg:#6bd7bc',
})
DEPTH = ColorDepth.DEPTH_1_BIT if 'NO_COLOR' in os.environ else None


class History(InMemoryHistory):
    def append_string(self, string):
        if not looks_sensitive(string) and len(string.encode()) <= 24000:
            super().append_string(string)
            del self._loaded_strings[100:]
            del self._storage[:-100]


class Palette(Completer):
    def __init__(self, session):
        self.session = session

    def get_completions(self, document, complete_event):
        typed = document.text_before_cursor
        if not typed.startswith('/') or '\n' in typed or document.text_after_cursor:
            return
        cmd, sep, prefix = typed[1:].partition(' ')
        if not sep:
            options = COMMANDS
            prefix = cmd
        else:
            options = self.session.choices(cmd.lower())
        for key, label in options.items():
            if key.startswith(prefix.lower()) and key != prefix:
                yield Completion(key, start_position=-len(prefix), display=key if sep else '/' + key,
                                 display_meta=clean(label))


def bindings():
    kb = KeyBindings()
    focused = has_focus(DEFAULT_BUFFER)

    @kb.add('enter', filter=focused)
    def submit(event):
        buf = event.current_buffer
        state = buf.complete_state
        if state and state.current_completion:
            buf.apply_completion(state.current_completion)
        else:
            buf.validate_and_handle()

    @kb.add('escape', 'enter', filter=focused)
    def newline(event):
        event.current_buffer.insert_text('\n')

    @kb.add('c-space', filter=focused)
    def menu(event):
        buf = event.current_buffer
        if not buf.text:
            buf.insert_text('/')
        buf.start_completion(select_first=False)

    return kb


def toolbar(session, width):
    route = ('cloud' if session.cloud else 'local') + ' / ' + session.model
    left = f'  {route}  '
    right = f'  {session.mode}'
    for part in ('    / commands', '    Alt+Enter newline', '    Ctrl+D exit'):
        if len(left + right + part) >= width:
            break
        right += part
    return FormattedText([('class:bottom-toolbar.' + ('alert' if session.cloud else 'route'), left),
                          ('class:bottom-toolbar', right)])


def create_editor(session, **devices):
    return PromptSession(
        message=FormattedText([('class:mark', '  > ')]),
        prompt_continuation=lambda *_: '  | ', multiline=True,
        completer=Palette(session), complete_while_typing=True,
        reserve_space_for_menu=6, key_bindings=bindings(),
        history=History(), enable_system_prompt=False, enable_open_in_editor=False,
        bottom_toolbar=lambda: toolbar(session, shutil.get_terminal_size().columns),
        style=STYLE, color_depth=DEPTH, **devices)


def show(message, kind='body'):
    lines = clean(message).split('\n')
    parts = []
    for i, line in enumerate(lines):
        style = kind
        if kind == 'home':
            style = ('title' if i == 0 else 'muted' if line.startswith('-') or i == len(lines)-1
                     else 'mark' if i == 2 else 'body')
        parts.append(('class:' + style, '  ' + line + '\n'))
    print_formatted_text(FormattedText(parts), style=STYLE, color_depth=DEPTH)


def confirm(message):
    token = str(1000 + secrets.randbelow(9000))
    show(message, 'warn')
    # A fresh, history-free prompt binds this decision to the displayed request.
    try:
        answer = PromptSession(history=InMemoryHistory(), style=STYLE, color_depth=DEPTH).prompt(
            f'  Type {token} to confirm or Enter to decline > ')
    except (EOFError, KeyboardInterrupt):
        return False
    return answer.strip() == token


@contextmanager
def progress():
    if not sys.stderr.isatty():
        yield
        return
    done = threading.Event()
    start = time.monotonic()

    def tick():
        while not done.wait(.4):
            elapsed = time.monotonic() - start
            marker = '|/-\\'[int(elapsed * 2.5) % 4]
            sys.stderr.write(f'\r  {marker} Omega   {elapsed:5.1f}s   Ctrl+C interrupt')
            sys.stderr.flush()

    worker = threading.Thread(target=tick, daemon=True)
    worker.start()
    try:
        yield
    finally:
        done.set()
        worker.join()
        sys.stderr.write('\r' + ' ' * min(40, shutil.get_terminal_size().columns - 1) + '\r')
        sys.stderr.flush()


def interact(session):
    session.confirm = confirm
    session.progress = progress
    show(session.home(shutil.get_terminal_size().columns), 'home')
    editor = create_editor(session)
    while True:
        try:
            line = editor.prompt()
        except KeyboardInterrupt:
            continue
        except EOFError:
            break
        try:
            reply = session.handle(line)
            if reply is None:
                break
            if line.strip().lower() == '/new':
                editor = create_editor(session)
            if reply:
                show(reply)
        except Blocked as exc:
            show(reason(str(exc)), 'warn')
        except KeyboardInterrupt:
            show('Interrupted. Check /queue and /events before retrying.', 'warn')
        except (sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
            show(f'{type(exc).__name__}. Check /queue and run omega doctor before retrying.', 'warn')
    return 0
