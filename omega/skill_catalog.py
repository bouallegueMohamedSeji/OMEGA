"""Small, read-only view of the registry. No file access or skill execution."""
from collections import Counter, defaultdict
import re
from omega.types import Blocked
from omega.redaction import looks_sensitive


def lookup(rows, query=''):
    if len(query) > 160 or looks_sensitive(query):
        raise Blocked('use_short_skill_keywords')
    groups = defaultdict(list)
    for item in rows:
        if item['type'] == 'skill' and item.get('eligibility') != 'protected':
            # Group identical SKILL.md files only. Assets can still differ.
            groups[item['fingerprint'] or item['id']].append(item)
    words = re.findall(r'[\w]+', query.casefold().replace('_', ' '))
    if query.strip() and not words:
        raise Blocked('use_skill_name_or_source')
    matches = []
    for copies in groups.values():
        origins = sorted({r['source'] for r in copies})
        names = sorted({r['name'] for r in copies})
        label = ' '.join(names).casefold().replace('_', ' ')
        index = label + ' ' + ' '.join(origins).casefold()
        if not all(w in index for w in words):
            continue
        flags = [k for k in ('manual', 'scripts', 'mcp_reference', 'synced')
                 if any(r['metadata'].get(k) for r in copies)]
        matches.append(dict(names=names, sources=origins, flags=flags,
                            entries=[r['id'] for r in copies], copies=len(copies)))
    matches.sort(key=lambda g: (query.casefold() not in map(str.casefold, g['names']),
                                g['names'][0].casefold(), g['entries'][0]))
    return {'inventory_only': True, 'entries': sum(map(len, groups.values())),
            'distinct_documents': len(groups),
            'by_source': dict(sorted(Counter(r['source'] for g in groups.values() for r in g).items())),
            'matches': matches}
