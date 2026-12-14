import sys,json,hashlib
from omega.discovery import skills,manifests,mcp,executable,HOME,fingerprint
from omega.database import tx,rows
from omega.events import emit
from omega.types import encode
from omega.adapters.deterministic import TOOLS

def details(tag):
    import re
    base=HOME/'.ollama/models'
    for f in (base/'manifests-v2').rglob('*'):
        if not f.is_file() or not tag.endswith(f.parent.name+':'+f.name):continue
        try:
            m=json.loads(f.read_bytes())
            digest=m['config']['digest']
            if not re.fullmatch('sha256:[0-9a-f]{64}',digest):return {}
            j=json.loads((base/'blobs'/digest.replace(':','-')).read_bytes())
            return {k:j.get(k) for k in ('model_family','model_type','file_type') if re.fullmatch(r'[\w. -]{1,48}',str(j.get(k,'')))}
        except (ValueError,OSError,KeyError,TypeError):return {}
    return {}

def protected(cfg,text):
    import re
    return any(re.search(r'(?<![a-z0-9])'+re.escape(p)+r'(?![a-z0-9])',text.lower()) for p in cfg['isolation']['deny'])

def collect(cfg):
    result=[]
    baseline={'claude':'2.1.346','codex':'0.177.4','agy':'1.5.30','hermes':'1.0.3',
              'opencode':'2.3.2','omp':'19.4.8','ollama':'0.40.21','llamacpp':'b12977','magnitude':'0.3.25'}
    def add(kind,key,name,origin,fp,eligibility,metadata,version=None):
        result.append((kind+':'+key,kind,name,version,origin,fp,eligibility,encode(metadata)))
    for kind,names in [('agent',('claude','codex','agy','hermes','opencode','omp')),
                       ('engine',('ollama','llamacpp','magnitude')),
                       ('executable',('python','git','rg','ffmpeg','nvidia-smi','node','uv','blender'))]:
        for name in names:
            path=executable(name)
            if name=='blender' and not path:
                path=next(iter(__import__('pathlib').Path('C:/Program Files/Blender Foundation').glob('Blender */blender.exe')),None)
            if not path:continue
            import os
            st=os.stat(path)
            stamp=hashlib.sha256(f'{path}:{st.st_size}:{st.st_mtime_ns}'.encode()).hexdigest()
            state='conditional' if name in ('claude','codex','agy','ollama','llamacpp') else 'inventory_only'
            add(kind,name,name,'local',stamp,state,{'auth':'unknown' if kind=='agent' else 'n/a','audit_version':baseline.get(name),
                'pool':cfg['providers'].get(name,{}).get('pool'),'performance':'see measurements','verified_this_build':False},
                sys.version.split()[0] if name=='python' else None)
    for tag,sha,path,ok,size,fp in manifests():
        eligible=any(v['tag']==tag and sha.startswith(v['blob']) for v in cfg['resources']['models'].values())
        role='protected' if protected(cfg,tag) else ('conditional' if eligible and ok else 'inventory_only')
        add('model',tag,tag,'ollama',fp,role,{**details(tag),'weight':sha[:12],'GiB':round(size/2**30,2),'weight_size_ok':ok,'tools_verified':False})
    for key,name,fp,meta in skills():
        if protected(cfg,key):  # isolated environment: keep only a count, never the name or path
            add('skill','protected:'+hashlib.sha256(key.encode()).hexdigest()[:12],'protected',meta['origin'],None,'protected',{'origin':meta['origin']})
        else:add('skill',key,name,meta['origin'],fp,'inventory_only',meta)
    for owner,k in mcp():add('mcp',owner+':'+k,k,owner,None,'inventory_only',{'auth':'unknown','verified':False})
    for tool in TOOLS:add('tool',tool,tool,'builtin',None,'local',{'literal_input':True},'1')
    for name in ('open-jev','local-jev'):
        path=HOME/name
        if (path/'pyproject.toml').is_file():
            add('engine',name,name,'local',fingerprint(path/'pyproject.toml'),'inventory_only',
                {'runtime_present':(path/'.venv/Scripts/python.exe').is_file(),'ready':'not probed','automatic_launch':False})
    return result

def refresh(db,cfg):
    found=collect(cfg)
    with tx(db):
        old=dict(db.execute("SELECT id,fingerprint FROM capabilities WHERE type='skill'"))
        db.execute('DELETE FROM capabilities')
        db.executemany('INSERT INTO capabilities VALUES(?,?,?,?,?,?,?,?)',found)
        changed=sum(old.get(v[0])!=v[5] for v in found if v[1]=='skill')
        emit(db,None,'registry.refreshed',count=len(found))
        if changed:emit(db,None,'skill.discovered',new_or_changed=changed)
    return len(found)
