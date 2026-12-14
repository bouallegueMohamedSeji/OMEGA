"""One bounded request to an already-running loopback service. No pull, stop or unload."""
import sys,json
from pathlib import Path

def command(exe,cfg,prompt,effort,model):
    # keep_alive 0: unload after the answer, so Omega never leaves a resident model that blocks its next task.
    body={'model':cfg['models'][model]['tag'],'messages':[{'role':'user','content':prompt}],'stream':False,'keep_alive':0,
          'options':{'num_ctx':cfg['models'][model].get('context',cfg['context']),'num_predict':2048,'temperature':0.35}}
    return [sys.executable,'-I','-B',str(Path(__file__).resolve())],json.dumps(body)

def parse(out):
    obj=json.loads(out)
    return obj.get('message',{}).get('content','') if obj.get('done') and not obj.get('error') else ''

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from omega.resources import api,blocking
    from omega.config import load
    from omega.discovery import manifests
    try:
        req=json.load(sys.stdin)
        expected={t:sha for t,_,_,ok,_,sha in manifests() if ok}
        installed={x['name']:x['digest'] for x in api('tags')['models']}
        tag=req['model']
        if not expected.get(tag) or installed.get(tag)!=expected[tag] or blocking(api('ps')['models']):
            sys.exit(75)
        print(json.dumps(api('chat',req,timeout=570)))
    except Exception:
        sys.exit(76)
