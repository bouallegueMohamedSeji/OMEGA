import json
def model_name(cfg,effort):
    return cfg['model'].replace('-xhigh','-'+effort)

def command(exe,cfg,prompt,effort):
    model=model_name(cfg,effort)
    return [exe,'--settings','{"useG1Credits":false}','--sandbox','--disable-slash-commands',
            '--mode','plan','--model',model,'--print-timeout','570s','--output-format','json','-p',prompt],''
def parse(out):
    obj=json.loads(out)
    return obj.get('response','') if obj.get('status')=='SUCCESS' else ''
