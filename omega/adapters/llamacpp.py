import re
from omega.discovery import weight
from omega.types import Blocked
def command(exe,cfg,prompt,effort,model):
    path=weight(cfg,model)
    if not path:raise Blocked('weight_not_verified')
    args=[exe,'-m',str(path),'--offline','--fit','on','--fit-target',str(cfg['gpu_min_free_mib']),
        '--load-mode','mmap','--no-mmproj','--no-warmup','--simple-io','--color','off','--no-display-prompt',
        '--no-show-timings','--single-turn','-t','4','-c',str(cfg['models'][model].get('context',cfg['context'])),'-b','256','-ub','128',
        '--reasoning','on','--reasoning-budget','1200','-n','2050','--temp','0.35']
    if model=='qwen4':args+=['--reasoning-effort',effort]
    return args+['-p',prompt],''
def parse(out):
    data=re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]','',out)
    for boundary in ('[End thinking]','</think>','<|channel>final','<|channel|>final','<channel|>'):
        data=data.rsplit(boundary,1)[-1]
    if 'OMEGA_FINAL:' not in data:return ''
    result=data.rsplit('OMEGA_FINAL:',1)[1].split('Exiting...')[0].strip()
    if any(t in result for t in ('[Start thinking]','<think>','<|channel|>analysis')):return ''
    return result
