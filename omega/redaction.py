"""Only metadata is journaled. Task material uses Windows current-user DPAPI."""
import re
import ctypes as c
from ctypes import wintypes as w

# Known credential shapes, plus key=value pairs (also JSON "key": "value") whose value is not a whole placeholder.
# Passwords count from 4 characters, other secrets from 8. Errs toward blocking: this screen gates cloud sends.
# shortcut: pattern screening misses secrets written as prose ("my password is hunter2"); a classifier would be the upgrade.
PLACEHOLDER=r'''(?!(?:os\.|process\.env|getenv|\$\{|\{\{|<[^>]*>|your[_ -]?\w*(?:key|token|secret|password)\b|x{3,}\b|\*{3,}|\.{3}))'''
SECRET=re.compile(r'''(?ix)
    -----BEGIN[ A-Z]*PRIVATE\ KEY
  | \b(?:ghp|gho|ghu|ghs|ghr)_[a-z0-9]{20,}
  | \bgithub_pat_\w{20,}
  | \bAKIA[0-9A-Z]{16}\b
  | \bAIza[\w-]{35}
  | \b[sr]k_(?:live|test)_[a-z0-9]{10,}
  | (?<![a-z0-9])sk-(?:ant-|proj-)?[\w-]{15,}
  | \bxox[abprs]-[a-z0-9-]{10,}
  | \beyJ[\w-]{8,}\.eyJ[\w-]{8,}\.
  | \bbearer\s+[\w.~+/=-]{8,}
  | ["']?\w*(?:password|passwd|pwd)["']?\s*[:=]\s*'''+PLACEHOLDER+r'''(?:"[^"\n]{4,}"|'[^'\n]{4,}'|[^\s'"<>,;]{4,})
  | ["']?\w*(?:api[_-]?key|secret|access[_-]?token|refresh[_-]?token|auth[_-]?token|token)["']?\s*[:=]\s*'''+PLACEHOLDER+r'''(?:"[^"\n]{8,}"|'[^'\n]{8,}'|[^\s'"<>,;]{8,})
''')

def looks_sensitive(value):
    return bool(SECRET.search(value))

class Blob(c.Structure):
    _fields_ = [('size',w.DWORD),('data',c.c_void_p)]

def transform(data, decrypt=False):
    src=c.create_string_buffer(data)
    inp=Blob(len(data),c.addressof(src))
    out=Blob()
    api=c.windll.crypt32
    fn=api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(c.byref(inp),None,None,None,None,1,c.byref(out)):
        raise ValueError('current-user protection failed')
    try:
        return c.string_at(out.data,out.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(out.data))
