import json
def command(exe,cfg,prompt,effort):
    return [exe,'--safe-mode','--no-session-persistence','--strict-mcp-config','--tools','','--no-chrome',
            '--disable-slash-commands','--model',cfg['model'],'--effort',effort,'--output-format','json','-p'],prompt
def parse(out):
    obj=json.loads(out)
    if obj.get('is_error') or obj.get('subtype','success')!='success':return ''
    return obj.get('result','')
