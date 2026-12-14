from omega.adapters import claude,codex,antigravity,llamacpp,ollama
from omega.types import LOCAL,Blocked
from omega.discovery import executable
from omega.health import classify
from omega.resources import local_cap
import re

MODULES={'claude':claude,'codex':codex,'agy':antigravity,'llamacpp':llamacpp,'ollama':ollama}

def compose(name,expect,prompt):
    prefix=('Answer the following self-contained request in text only. Do not use tools, files, external actions '
            'or subagents. Do not create artifacts. Return only the final answer. ')
    if name=='llamacpp':prefix+='Start the final answer with the literal marker OMEGA_FINAL: followed by the answer. '
    if expect=='json':prefix+='Give a JSON object or array with no markdown fences. '
    return prefix+'\nRequest:\n'+prompt

def build(name,spec,cfg,prompt):
    exe=executable(name)
    if not exe:raise Blocked('not_installed')
    effort=cfg['modes'][spec['mode']]['effort']
    q=compose(name,spec['expect'],prompt)
    if name in LOCAL:
        if len(q.encode())>local_cap(cfg['resources'],spec['model']):raise Blocked('local_context_budget')
        return MODULES[name].command(exe,cfg['resources'],q,effort,spec['model'])
    return MODULES[name].command(exe,cfg['providers'][name],q,effort)

def normalize(name,code,out,err,reason):
    if reason:return None,reason,None
    if not code:
        try:
            text=MODULES[name].parse(out)
            if isinstance(text,str) and text.strip():
                # Secret-like answers are kept encrypted and flagged by the controller, never discarded.
                return text.strip(),None,None
        except (KeyError,ValueError,TypeError,AttributeError,RecursionError):pass
    # Classify explicit rejections only. Model text is never interpreted as an error.
    if name=='ollama' and code==75:return None,'existing_residency',None
    if name in LOCAL:return None,'local_failure',None
    data=err
    if name=='codex' and any(t in out for t in ('"item.started"','"item.completed"')):
        return None,'UNKNOWN',None
    if name=='agy' and code:
        import json
        try:
            envelope=json.loads(out)
            if envelope.get('num_turns',0)>0:return None,'UNKNOWN',None
        except (ValueError,TypeError,AttributeError):
            if out.strip():return None,'UNKNOWN',None
    data+=error_fields(out)
    delay=re.search(r'(?i)retry[-_ ]after["\s:=]+(\d{1,8})',data)
    return None,classify(data),min(int(delay[1]),3600) if delay else None

def error_fields(out):
    """Text of structured error envelopes only (JSON or JSONL). Raw stdout may be model prose."""
    import json
    found=''
    for line in (out[:65536].splitlines() or ['']):
        try:obj=json.loads(line)
        except (ValueError,RecursionError):continue
        if not isinstance(obj,dict):continue
        if obj.get('is_error') or obj.get('status')=='ERROR' or obj.get('type') in ('error','turn.failed'):
            for k in ('error','message','result'):
                if k in obj:found+=' '+str(obj[k])
    if not found:
        try:obj=json.loads(out)  # a single pretty-printed envelope
        except (ValueError,RecursionError):return ''
        if isinstance(obj,dict) and (obj.get('is_error') or obj.get('status')=='ERROR'):
            found=' '+str(obj.get('error',''))+' '+str(obj.get('result',''))
    return found
