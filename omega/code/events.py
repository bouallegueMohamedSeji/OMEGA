"""One event vocabulary for every engine (tool kinds follow the Agent Client Protocol)."""
from dataclasses import dataclass, field

KINDS = ('read', 'search', 'edit', 'delete', 'move', 'execute', 'fetch', 'think', 'other')
CHOICES = ('once', 'always', 'reject', 'reject_always')


@dataclass(frozen=True)
class Text:
    delta: str


@dataclass(frozen=True)
class Thought:
    delta: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    kind: str
    title: str
    paths: tuple = ()
    command: str = ''
    sig: str = ''  # tool name and full input, for the loop guard


@dataclass(frozen=True)
class ToolUpdate:
    id: str
    status: str  # in_progress | completed | failed
    output: str = ''


@dataclass(frozen=True)
class Diff:
    path: str
    old: str
    new: str


@dataclass(frozen=True)
class Approval:
    id: str
    kind: str
    title: str
    paths: tuple = ()
    command: str = ''
    tool: str = ''
    preview: str = ''  # the proposed change as a short diff, when the engine says what it will write
    data: dict = field(default_factory=dict, compare=False)  # engine-private, never shown or logged


@dataclass(frozen=True)
class Usage:
    input: int = 0
    output: int = 0
    cost_usd: float | None = None


@dataclass(frozen=True)
class Quota:
    used: float  # 0..1 of the provider window
    resets_at: int | None = None


@dataclass(frozen=True)
class Notice:
    code: str
    detail: str = ''


@dataclass(frozen=True)
class TurnEnd:
    status: str  # done | interrupted | failed | limit
    reason: str = ''
