"""Read-only briefings for people and native agents. No agent calls or source imports."""
import ast
import re
from omega import diagnostics, discovery
from omega.types import Blocked
from omega.redaction import looks_sensitive


def agents(db, cfg):
    providers = {p['adapter']: p for p in diagnostics.providers(db, cfg)}
    results = []
    for name in ('codex', 'claude', 'agy', 'hermes', 'opencode', 'omp', 'llamacpp', 'ollama'):
        provider = providers.get(name)
        profile = cfg['providers'].get(name, {})
        counts = db.execute(
            'SELECT count(*),coalesce(sum(success),0),count(*)-count(success),'
            'round(avg(duration_ms)) FROM measurements WHERE capability_id=?', (name,)
        ).fetchone()
        results.append({
            'name': name, 'installed': provider['installed'] if provider else bool(discovery.executable(name)),
            'scope': ('native_only' if not provider else
                      'local_opt_in' if name == 'ollama' else
                      'local_text' if name == 'llamacpp' else 'public_text_with_confirmation'),
            'configured_model': profile.get('model'),
            'pool': profile.get('pool'), 'block': provider['block'] if provider else None,
            'authentication': provider['authentication'] if provider else 'unknown',
            'quota': provider['quota'] if provider else 'unknown',
            'measurements': counts[0], 'accepted': counts[1], 'unscored': counts[2],
            'mean_ms': counts[3],
        })
    return results


def code_map(root, query='', budget=3600):
    """Bound the UTF-8 size of the displayed map. Only Omega's own Python modules."""
    if len(query) > 120 or looks_sensitive(query):
        raise Blocked('use_short_symbol_keywords')
    words = re.findall(r'\w+', query.casefold())
    if query.strip() and not words:
        raise Blocked('use_module_or_symbol')
    candidates = []
    skipped = 0
    package = root / 'omega'
    for folder in (package, package / 'adapters'):
        if folder.resolve() != folder:
            continue
        for file in sorted(folder.glob('*.py'))[:128]:
            if not file.stem.isidentifier() or file.resolve() != file or not file.is_file():
                continue
            path = file.relative_to(root).as_posix()
            try:
                with file.open('rb') as src:
                    data = src.read(131073)
                if len(data) > 131072:
                    skipped += 1
                    continue
                tree = ast.parse(data)
            except (OSError, SyntaxError, ValueError, RecursionError):
                skipped += 1
                continue
            functions = (ast.FunctionDef, ast.AsyncFunctionDef)
            symbols = []
            for node in tree.body:
                if isinstance(node, functions + (ast.ClassDef,)) and not node.name.startswith('_'):
                    symbols.append((node.name, node.lineno))
                    if isinstance(node, ast.ClassDef):
                        symbols.extend((node.name + '.' + m.name, m.lineno) for m in node.body
                                       if isinstance(m, functions) and not m.name.startswith('_'))
            if not symbols:
                continue
            label = file.stem.casefold()
            hits = [(s, n) for s, n in symbols
                    if all(w in (path + ' ' + s).casefold() for w in words)]
            if not hits:
                continue
            priority = 2 if label in words else int(any(s.casefold() in words for s, _ in hits))
            candidates.append((-priority, path, hits))
    lines = []
    omitted = 0
    for _, path, hits in sorted(candidates):
        head = path + '  '
        row = head
        for symbol, line in hits:
            proposed = row + (', ' if row != head else '') + f'{symbol}@{line}'
            if len('\n'.join(lines + [proposed]).encode()) > budget:
                omitted += 1
            else:
                row = proposed
        if row != head:
            lines.append(row)
    return {'scope': 'omega/*.py + omega/adapters/*.py', 'map': '\n'.join(lines),
            'omitted_symbols': omitted, 'skipped_files': skipped, 'byte_limit': budget}
