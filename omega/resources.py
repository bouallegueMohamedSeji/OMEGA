import ctypes as c
import os,subprocess,shutil,json,urllib.request
from omega.types import Blocked

def api(path,body=None,timeout=2):
    if path not in ('version','tags','ps','chat'):raise ValueError('unsupported API')
    class Direct(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args):return None
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),Direct())
    req=urllib.request.Request('http://127.0.0.1:11434/api/'+path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type':'application/json'})
    with op.open(req,timeout=timeout) as response:
        return json.loads(response.read(2**21))

COEXIST_MIB=2048  # small always-on models (qwen3guard, embeddings) do not count as residents; VRAM is still checked

def blocking(models):
    """Resident Ollama models large enough to compete for the GPU."""
    return [m for m in models if m.get('size_vram',m.get('size',0))>COEXIST_MIB*2**20]

def local_cap(conf,model):
    """Largest composed local prompt in bytes: context minus output tokens and a margin, at ~3 bytes per token."""
    return (conf['models'][model].get('context',conf['context'])-2050-256)*3

def telemetry():
    data={'ram':None,'commit':None,'vram':None,'gpu_total':None,'util':None,'resident':None,'render':None}
    mem=c.create_string_buffer(64)
    c.c_uint32.from_buffer(mem).value=64
    if c.windll.kernel32.GlobalMemoryStatusEx(c.byref(mem)):
        for k,i in [('ram',16),('commit',32)]:
            data[k]=c.c_uint64.from_buffer(mem,i).value//2**20
    try:
        args=[os.path.join(os.environ['SystemRoot'],'System32','nvidia-smi.exe'),'--query-gpu=memory.free,memory.total,utilization.gpu','--format=csv,noheader,nounits']
        values=subprocess.check_output(args,timeout=4,text=True,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        data['vram'],data['gpu_total'],data['util']=map(int,values.splitlines()[0].split(','))
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):pass
    try:
        names=subprocess.check_output([os.path.join(os.environ['SystemRoot'],'System32','tasklist.exe'),'/FO','CSV','/NH'],timeout=4,creationflags=subprocess.CREATE_NO_WINDOW).lower()
        data['render']=any(x in names for x in (b'"blender.exe"',b'"ffmpeg.exe"'))
    except (OSError,subprocess.SubprocessError):pass
    try:data['resident']=len(blocking(api('ps')['models']))
    except urllib.error.URLError as e:
        if isinstance(e.reason,ConnectionRefusedError):data['resident']=0
    except (OSError,ValueError,KeyError):pass
    return data

def admission(data,conf,model,running=False,engine='llamacpp'):
    if any(data.get(k) is None for k in ('ram','commit','vram','util','render','resident')):return 'telemetry_missing'
    if data['render']:return 'external_renderer'
    if data['resident'] and (not running or engine!='ollama' or data['resident']>1):return 'existing_residency'
    if not running:
        if data['util']>conf['max_preflight_gpu_percent']:return 'gpu_busy'
        for k in ('ram','commit','vram'):
            if data[k]<conf['models'][model][k]:return k+'_headroom'
    else:
        for k,threshold in [('ram',conf['ram_min_free_mib']),('commit',conf['commit_min_free_mib']),('vram',conf['gpu_min_free_mib'])]:
            if data[k]<threshold:return k+'_pressure'
    return None
