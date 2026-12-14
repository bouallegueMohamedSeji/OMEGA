import json
def command(exe,cfg,prompt,effort):
    return [exe,'exec','--ephemeral','--json','--ignore-user-config','--skip-git-repo-check',
            '--sandbox','read-only','--model',cfg['model'],'-c','model_reasoning_effort="'+effort+'"','-'],prompt

def parse(out):
    items=[json.loads(x) for x in out.splitlines() if x.strip()]
    if not items or items[-1].get('type')!='turn.completed':return ''
    return '\n'.join(i['item']['text'] for i in items if i.get('type')=='item.completed' and i.get('item',{}).get('type')=='agent_message')
