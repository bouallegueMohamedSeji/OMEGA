"""Read-only evidence and explicit, single-task requests shared by Desk and Vessel."""
from dataclasses import dataclass
from types import SimpleNamespace
import json
from omega import tasks, cli, verification, checkpoints, policy, diagnostics
from omega.adapters import antigravity, base, deterministic
from omega.types import Blocked, CLOUD, IDLE, encode

LABELS = {
    'stats': 'Word count', 'json': 'Format JSON', 'sha256': 'SHA-256 digest',
    'lines': 'Sort unique lines', 'frequencies': 'Word frequency',
    'claude': 'Claude', 'codex': 'Codex', 'agy': 'Gemini',
}
NEXT = {
    'QUEUED': 'Resume when ready', 'WAITING_RESOURCE': 'Resume when resources are free',
    'RETRY_WAIT': 'Check provider availability before retrying',
    'WAITING_APPROVAL': 'Renew approval in the CLI', 'PAUSED': 'Inspect the last attempt',
    'RUNNING': 'Working', 'CANCEL_REQUESTED': 'Stopping',
    'RECOVERY_REQUIRED': 'Reconcile possible effects before retrying',
    'VERIFYING': 'Read the answer and decide', 'COMPLETED': 'View the saved result',
    'FAILED': 'Inspect the failure', 'CANCELLED': 'Cancelled',
}


def provider_model(cfg, provider, mode):
    if provider == 'agy':
        return antigravity.model_name(cfg['providers'][provider], cfg['modes'][mode]['effort'])
    return cfg['providers'][provider]['model']


def board(db):
    # Show pending work first, with the most urgent exceptions at the top.
    data = db.execute("""SELECT id,status,mode,updated_at,policy_snapshot FROM tasks
        ORDER BY CASE WHEN status='RECOVERY_REQUIRED' THEN 0
          WHEN status IN ('RUNNING','CANCEL_REQUESTED') THEN 1
          WHEN status='VERIFYING' THEN 2
          WHEN status IN ('COMPLETED','CANCELLED','FAILED') THEN 4 ELSE 3 END,
          updated_at DESC,rowid DESC LIMIT 100""")
    items = []
    for row in data:
        spec = json.loads(row['policy_snapshot'])
        route = spec['tool'] or (spec['model'] if spec['provider'] == 'llamacpp' else spec['provider'])
        items.append(dict(id=row['id'], route=LABELS.get(route, route), status=row['status'],
                          mode=row['mode'], updated=row['updated_at'], next=NEXT.get(row['status'], 'Check status')))
    return items


def proof(db, key):
    """Only existing journal metadata. No artifact reads, writes or model calls."""
    task = tasks.get(db, key)
    key = task['id']
    spec = json.loads(task['policy_snapshot'])
    cp = tasks.latest(db, key)
    attempt = db.execute('SELECT adapter_id,model,reason FROM attempts WHERE task_id=? ORDER BY rowid DESC LIMIT 1',
                         (key,)).fetchone()
    checks = [r[0] for r in db.execute('SELECT result FROM verifications WHERE task_id=? AND attempt_id=? ORDER BY rowid',
                                      (key, cp['attempt_id'] if cp else None))]
    latest = checks[-1] if checks else None
    if latest == 'accepted' and task['status'] == 'COMPLETED':
        verdict = 'recomputed' if spec['tool'] else 'accepted_by_user'
    elif latest == 'failed':
        verdict = 'check_failed'
    elif latest == 'structure_passed':
        verdict = 'structure_only'
    else:
        verdict = 'unverified'
    return dict(id=key, status=task['status'], mode=task['mode'], updated=task['updated_at'],
                tool=spec['tool'], source=attempt['adapter_id'] if attempt else spec['provider'],
                model=attempt['model'] if attempt else None,
                reason=attempt['reason'] if attempt else None, verdict=verdict,
                artifact_sha256=cp['artifact_hash'] if cp else None,
                next=NEXT.get(task['status'], 'Check status'),
                flagged_sensitive=bool(db.execute("SELECT 1 FROM events WHERE task_id=? AND event_type='output.flagged_sensitive'",
                                                  (key,)).fetchone()),
                local_resume=task['status'] in IDLE and not (spec['included'] or spec['shared_ollama']))


def describe(record):
    verdict = {
        'recomputed': 'Local tool output matched a repeat calculation.',
        'accepted_by_user': 'Accepted by a person. Factual accuracy was not tested.',
        'structure_only': 'Format passed. Accuracy still needs review.',
        'check_failed': 'The saved answer failed its check.',
        'unverified': 'No verified result yet.',
    }[record['verdict']]
    origin = record['tool'] or record['source']
    digest = record['artifact_sha256']
    lines = [f"{record['id'][:8]}    {record['status'].replace('_', ' ')}",
             f"{LABELS.get(origin, origin)}  /  {record['mode']}", verdict]
    if record['reason']:
        lines.append(record['reason'].replace('_', ' '))
    if digest:
        lines.append('Checkpoint SHA-256  ' + digest[:16])
    if record.get('flagged_sensitive'):
        lines.append('Careful: this answer looks like it contains a password or key.')
    lines.append(record['next'])
    return '\n'.join(lines)


def open_checked(db, root, key):
    """Explicit open. Verify the exact encrypted checkpoint, then check its contents."""
    t = tasks.get(db, key)
    spec = json.loads(t['policy_snapshot'])
    cp = tasks.latest(db, t['id'])
    if not cp:
        raise Blocked('no_result')
    try:
        answer = checkpoints.read(root, cp['state_ref'], cp['artifact_hash'])
        if spec['tool']:
            request = checkpoints.read(root, t['objective_ref'], t['objective_hash'])
            valid = answer == encode(deterministic.execute(spec['tool'], request))
        else:
            valid = verification.check(answer, spec['expect'])
    except (OSError, ValueError, OverflowError, RecursionError):
        raise Blocked('checkpoint_could_not_be_verified') from None
    if not valid:
        raise Blocked('saved_result_failed_check')
    return answer, cp['artifact_hash']


def accept_opened(db, root, key, opened):
    record = proof(db, key)
    if record['status'] != 'VERIFYING' or record['verdict'] != 'structure_only':
        raise Blocked('no_pending_answer')
    if not opened or opened != (record['id'], record['artifact_sha256']):
        raise Blocked('open_this_answer_before_accepting')
    # verification.verify opens the artifact again inside the controller transaction.
    verification.verify(db, root, record['id'], accept=True)


@dataclass(frozen=True)
class Draft:
    route: str
    mode: str
    text: str

    @property
    def cloud(self):
        return self.route in CLOUD

    @property
    def tool(self):
        return self.route if self.route in deterministic.TOOLS else None

    def destination(self, cfg):
        if self.cloud:
            return LABELS[self.route] + ' / ' + provider_model(cfg, self.route, self.mode)
        if self.tool:
            return 'On this PC / ' + LABELS[self.tool]
        return 'On this PC / ' + self.route

    def options(self, cfg, approved=False):
        if self.text == '-':
            raise Blocked('stdin_marker_reserved')
        if self.cloud and self.mode in ('offline', 'local'):
            raise Blocked('cloud_disabled_in_this_mode')
        if self.cloud and not approved:
            raise Blocked('cloud_send_declined')
        spec = dict(mode=self.mode, model='gemma' if self.tool or self.cloud else self.route,
                    provider='auto' if self.tool else self.route if self.cloud else 'llamacpp',
                    tool=self.tool, classification='public' if self.cloud else 'general',
                    included=[self.route] if self.cloud else [], expect='text', shared_ollama=False)
        policy.validate(spec, self.text, cfg)
        return spec

    def preflight(self, root, cfg, db):
        if self.cloud:
            from omega.redaction import looks_sensitive
            if not self.text.strip() or len(self.text.encode()) > 24000 or self.text == '-':
                raise Blocked('check_request_length')
            if self.mode not in cfg['modes'] or self.mode in ('offline', 'local'):
                raise Blocked('cloud_disabled_in_this_mode')
            if looks_sensitive(self.text):
                raise Blocked('sensitive_input')
            p = next(p for p in diagnostics.providers(db, cfg) if p['adapter'] == self.route)
            return p['block'] or (None if p['installed'] else 'not_installed')
        spec = self.options(cfg)
        if not self.tool:
            base.build('llamacpp', spec, cfg, self.text)
        args = SimpleNamespace(cmd='run', prompt=self.text, dry_run=True, enqueue=False, **spec)
        return cli.execute(args, root, cfg, db)['candidates'][0]['blocked']

    def queue(self, root, cfg, db, approved=False):
        spec = self.options(cfg, approved)
        if not self.cloud and not self.tool:
            base.build('llamacpp', spec, cfg, self.text)
        args = SimpleNamespace(cmd='run', prompt=self.text, dry_run=False, enqueue=True, **spec)
        return cli.execute(args, root, cfg, db)['id']
