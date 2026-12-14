"""Per-turn snapshots for /undo, stored as git refs. The user's index, stash and HEAD are never touched.

Each turn snapshots the whole repository working tree (tracked and untracked, .gitignore respected) before
and after, through a throwaway index. Undo touches only files the turn changed and that nobody changed
since, so your own later edits are never thrown away. Shell-command edits are covered too.
"""
import os, re, shutil, subprocess, tempfile
from pathlib import Path

REF = 'refs/omega/turns/'
ID = {'GIT_AUTHOR_NAME': 'omega', 'GIT_AUTHOR_EMAIL': 'omega@localhost',
      'GIT_COMMITTER_NAME': 'omega', 'GIT_COMMITTER_EMAIL': 'omega@localhost'}


def git(cwd, *args, env=None, check=True, raw=False):
    exe = shutil.which('git')
    if not exe:
        raise OSError('git_missing')
    try:
        r = subprocess.run([exe, '-c', 'core.quotepath=false', *args], cwd=cwd, env=env, capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=120)
    except subprocess.SubprocessError:
        raise OSError('git_timeout') from None
    if check and r.returncode:
        raise OSError('git_failed')
    return r.stdout if raw else r.stdout.decode('utf-8', 'replace').strip()


def repo(cwd):
    try:
        return git(cwd, 'rev-parse', '--show-toplevel')
    except OSError:
        return None


def tree(root):
    """Tree id of the current working tree, via a throwaway index."""
    fd, index = tempfile.mkstemp(prefix='omega-index-')
    os.close(fd)
    os.unlink(index)
    env = {**os.environ, 'GIT_INDEX_FILE': index}
    try:
        git(root, 'add', '-A', '--', '.', env=env)
        return git(root, 'write-tree', env=env)
    finally:
        if os.path.exists(index):
            os.unlink(index)


def snapshot(cwd, label):
    """Ref name of a new snapshot of the whole repository, or None outside a git repository."""
    root = repo(cwd)
    if not root:
        return None
    commit = git(root, 'commit-tree', tree(root), '-m', 'omega turn ' + label, env={**os.environ, **ID})
    ref = REF + label
    git(root, 'update-ref', ref, commit)
    return ref


def changes(root, a, b):
    """{path: (old_blob or None, new_blob or None)} between two tree-ish, submodules skipped."""
    out = git(root, 'diff', '--raw', '-z', '--no-renames', '--no-abbrev', a, b, raw=True).split(b'\0')
    found = {}
    for meta, path in zip(out[0::2], out[1::2]):
        fields = meta.decode().lstrip(':').split()
        if len(fields) < 5 or '160000' in fields[:2]:
            continue
        zero = lambda s: None if set(s) == {'0'} else s
        found[path.decode('utf-8', 'replace')] = (zero(fields[2]), zero(fields[3]))
    return found


def plan(cwd, before, after):
    """(restore, kept): paths the turn changed that can be put back, and paths changed again since."""
    root = repo(cwd)
    turn = changes(root, before + '^{tree}', after + '^{tree}')
    since = changes(root, after + '^{tree}', tree(root))
    return sorted(p for p in turn if p not in since), sorted(p for p in turn if p in since)


def undo(cwd, before, after):
    """Put back files the turn changed (and nobody changed since); delete files it created."""
    root = Path(repo(cwd))
    restore, kept = plan(cwd, before, after)
    turn = changes(str(root), before + '^{tree}', after + '^{tree}')
    for path in restore:
        target = root / path
        old = turn[path][0]
        if old is None:
            if target.is_file():
                target.unlink()
            continue
        # --filters applies the repository's own checkout conversions (line endings, LFS), like a checkout would.
        data = git(str(root), 'cat-file', '--filters', f'{before}:{path}', raw=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return restore, kept


def shortstat(cwd, before, after):
    """(files, added, removed) changed between two snapshots."""
    root = repo(cwd)
    text = git(root, 'diff', '--shortstat', before + '^{tree}', after + '^{tree}')
    num = lambda pattern: int(m.group(1)) if (m := re.search(pattern, text)) else 0
    return num(r'(\d+) files? changed'), num(r'(\d+) insertion'), num(r'(\d+) deletion')


def diffstat(cwd, ref):
    root = repo(cwd)
    return git(root, 'diff', '--stat', ref + '^{tree}', tree(root))


def prune(cwd, keep=50):
    """Keep only the newest snapshots."""
    refs = git(cwd, 'for-each-ref', '--sort=-creatordate', '--format=%(refname)', REF, check=False).splitlines()
    for ref in refs[keep:]:
        git(cwd, 'update-ref', '-d', ref, check=False)
