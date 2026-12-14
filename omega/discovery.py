"""Metadata only. Never import a discovered skill or execute its scripts."""
from pathlib import Path
from collections import Counter
import shutil,hashlib,json,re,os,sys
from omega.config import ROOT

HOME=Path.home()
LLAMA=HOME/'llama.cpp/bin/llama-cli.exe'

def fingerprint(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()

def manifests():
    base=HOME/'.ollama/models'
    for f in (base/'manifests-v2').rglob('*'):
        if not f.is_file():continue
        try:
            m=json.loads(f.read_bytes())
            layers=m['layers']
            weight=next(l for l in layers if l['mediaType'].endswith('.model'))
            sha=weight['digest']
            if not re.fullmatch('sha256:[a-f0-9]{64}',sha):continue
            path=base/'blobs'/sha.replace(':','-')
            tag=f.parent.name+':'+f.name
            if 'hf.co' in f.parts:tag='hf.co/'+f.parent.parent.name+'/'+tag
            yield tag,sha[7:],path,path.is_file() and path.stat().st_size==weight['size'],sum(l['size'] for l in layers),fingerprint(f)
        except (KeyError,StopIteration,ValueError,OSError,TypeError):continue

def executable(name):
    if name=='llamacpp':return str(LLAMA) if LLAMA.is_file() else None
    path=shutil.which(name)
    if not path and name=='codex':
        # The Codex app keeps its CLI off PATH. This copy becomes the live codex worker (each send still needs
        # per-run confirmation). The app manages and may replace it; no live run through Omega has been made yet.
        bundled=HOME/'.codex/.sandbox-bin/codex.exe'
        return str(bundled) if bundled.is_file() else None
    if not path or not Path(path).is_absolute():return None
    # Do not resolve native workers from the caller's current project.
    allow=(HOME/'AppData',HOME/'.local/bin',HOME/'.cargo/bin',Path('C:/Program Files'),Path('C:/Windows'),Path(sys.executable).parent)
    return path if any(Path(path).is_relative_to(r) for r in allow) else None

def weight(conf,model):
    meta=conf['models'][model]
    for tag,sha,path,present,*_ in manifests():
        if tag==meta['tag'] and present and sha.startswith(meta['blob']):return path
    return None

def skills():
    roots={'claude':'.claude/skills','codex':'.agents/skills','agy':'.gemini/config/skills',
           'agy-legacy':'.gemini/skills','hermes':'AppData/Local/hermes/skills','opencode':'.config/opencode/skills',
           'codex-personal':'.codex/skills','omega':'Omega/.agents/skills'}
    for owner,rel in roots.items():
        base=HOME/rel
        for f in base.rglob('SKILL.md'):
            parts=f.relative_to(base).parts
            if any(p.startswith('.') for p in parts[:-1]):continue
            try:
                if not f.resolve().is_relative_to(base.resolve()) or f.stat().st_size>1024*1024:continue
                s=f.read_text(encoding='utf-8-sig',errors='ignore')
                meta={'scripts':(f.parent/'scripts').exists(),'mcp_reference':bool(re.search(r'mcp__\w+',s)),
                      'manual':bool(re.search('(?im)^disable-model-invocation: *true',s)),
                      'origin':owner,'synced':parts[0]=='synced','verified':False}
                yield owner+':'+('/'.join(parts[:-1])),f.parent.name,fingerprint(f),meta
            except OSError:continue

def mcp():
    for owner,p in [('claude','.claude.json'),('agy','.gemini/config/mcp_config.json'),('opencode','.config/opencode/opencode.json')]:
        try:
            j=json.loads((HOME/p).read_text(encoding='utf-8-sig'))
            for k in j.get('mcpServers',j.get('mcp',{})):
                if re.fullmatch(r'[\w.-]{1,70}',k):yield owner,k
        except (ValueError,OSError,TypeError):pass
    for owner,p in [('codex','.codex/config.toml'),('hermes','AppData/Local/hermes/config.yaml')]:
        try:
            s=(HOME/p).read_text(encoding='utf-8-sig')
            if owner=='codex':
                import tomllib
                names=tomllib.loads(s).get('mcp_servers',{})
            else:
                section=re.search(r'(?m)^mcp_servers:[ \t]*\n((?:[ \t]+[^\n]*\n?)*)',s)
                names=re.findall(r'(?m)^  ([\w.-]+):',section[1]) if section else []
            for k in names:
                if re.fullmatch(r'[\w.-]{1,70}',k):yield owner,k
        except (OSError,ValueError):pass
