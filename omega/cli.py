"""One-shot commands and an optional foreground interactive client."""
import argparse,sys,sqlite3,json,os
from omega import config,policy,tasks,registry,controller,recovery,verification,diagnostics,resources,backup,checkpoints,routing,health
from omega.windows_jobs import mutex
from omega.database import connect,rows,tx
from omega.types import Blocked,CLOUD,LOCAL,IDLE
from omega.adapters.deterministic import TOOLS

def parser(cfg):
    p=argparse.ArgumentParser(prog='omega',description='Omega 4.1 | independent foreground controller')
    subs=p.add_subparsers(dest='cmd')
    subs.add_parser('desk',help='Open the native Omega Review Desk')
    subs.add_parser('web',help='Open Omega in a browser window (this PC only)')
    subs.add_parser('board',help='Show task metadata and next actions')
    subs.add_parser('proof',help='Show verification evidence without opening task content').add_argument('id')
    subs.add_parser('agents',help='Show native interfaces and measured outcomes')
    s=subs.add_parser('map',help='Find Omega modules and symbols without loading their code')
    s.add_argument('query',nargs='?',default='')
    s=subs.add_parser('code',help='Work on this folder with an agent (Claude Code, Codex or Gemini)')
    s.add_argument('prompt',nargs='?',help='First message')
    s.add_argument('--engine',choices=('auto','claude','codex','agy'))
    s.add_argument('--mode',choices=('read','ask','auto','edit','full'))
    s.add_argument('--cwd',help='Folder to work in (default: the current folder)')
    s.add_argument('-c','--continue',dest='resume',action='store_true',help='Continue the latest session in this folder')
    s=subs.add_parser('shell',aliases=['vessel','chat'],help='Open the interactive Vessel console')
    s.add_argument('--preview',action='store_true',help='Show the landing page and exit')
    for cmd in ('status','doctor','providers','gpu','tasks','queue','inventory','models','skills','capabilities','backup'):
        s=subs.add_parser(cmd)
        if cmd in ('capabilities','skills','models','inventory'):
            s.add_argument('--refresh',action='store_true')
            s.add_argument('--type',choices=['skill','mcp','model','tool','agent','engine','executable'])
        if cmd=='skills':s.add_argument('--find',metavar='WORDS',help='Search skill names and sources, grouping identical SKILL.md documents')
        if cmd=='providers':s.add_argument('--revalidated',choices=CLOUD,help='Record manual revalidation after a reset')
    s=subs.add_parser('run',help='Submit one self-contained literal input or use - to read stdin')
    s.add_argument('prompt')
    s.add_argument('--mode',choices=list(cfg['modes']),default=cfg['omega']['default_mode'])
    s.add_argument('--class',dest='classification',choices=['general','public','private','protected'],default='general')
    s.add_argument('--tool',choices=TOOLS)
    s.add_argument('--provider',choices=('auto',)+CLOUD+LOCAL,default='auto')
    s.add_argument('--included',nargs='+',choices=CLOUD,default=[],help='Confirm included usage and disabled overages for these public routes')
    s.add_argument('--model',choices=list(cfg['resources']['models']),default='gemma',help='Local model alias')
    s.add_argument('--shared-ollama',action='store_true',help='Opt in to the existing local server for this general task')
    s.add_argument('--expect',choices=['json','text'],default='text')
    s.add_argument('--dry-run',action='store_true')
    s.add_argument('--enqueue',action='store_true')
    for cmd in ('resume','cancel','verify','inspect','result','recover','events'):
        s=subs.add_parser(cmd)
        s.add_argument('id',nargs='?' if cmd in ('recover','events') else None)
        if cmd=='verify':
            s.add_argument('--accept',action='store_true')
            s.add_argument('--opened',metavar='SHA256',help='artifact_sha256 of the answer you read (from result); 12+ hex characters')
        if cmd=='resume':s.add_argument('--included',nargs='+',choices=CLOUD,default=[])
        if cmd=='recover':s.add_argument('--resolve',choices=('safe','abandon'))
    return p

def summary(db,key):
    t=tasks.get(db,key)
    return {'id':key,'status':t['status'],'mode':t['mode'],'spent_ms':t['spent_ms'],
            'last':rows(db,'SELECT event_type,payload_json FROM events WHERE task_id=? ORDER BY sequence DESC LIMIT 1',key),
            'result_available':bool(tasks.latest(db,key)),
            'flagged_sensitive':bool(db.execute("SELECT 1 FROM events WHERE task_id=? AND event_type='output.flagged_sensitive'",(key,)).fetchone())}

def execute(args,root,cfg,db):
    cmd=args.cmd or 'status'
    if cmd=='run':
        if args.prompt=='-' and sys.stdin.isatty():raise Blocked('use_a_pipe_for_stdin')
        prompt=sys.stdin.read(24001) if args.prompt=='-' else args.prompt
        spec={k:getattr(args,k) for k in ('mode','classification','tool','provider','model','included','expect','shared_ollama')}
        policy.validate(spec,prompt,cfg)
        if args.dry_run:
            candidates=routing.choices(db,spec,cfg)
            gpu=None if args.tool else resources.telemetry()
            for c in candidates:
                if c['adapter'] in LOCAL and not c['blocked']:
                    c['blocked']=resources.admission(gpu,cfg['resources'],spec['model'])
            return {'mode':spec['mode'],'candidates':candidates,'gpu':gpu,
                    'limits':cfg['omega'],'verification':'deterministic' if args.tool else 'structure then explicit acceptance'}
        key=tasks.create(db,root,prompt,spec)
        if not args.enqueue:
            try:controller.dispatch(db,root,cfg,key,args.included)
            except Blocked as e:
                if str(e) not in ('worker_busy','outstanding_lease'):raise
        data=summary(db,key)
        if data['result_available']:
            cp=tasks.latest(db,key)
            data['output']=checkpoints.read(root,cp['state_ref'],cp['artifact_hash'])
            data['artifact_sha256']=cp['artifact_hash']
        return data
    if cmd in ('proof','board'):
        from omega import review
        return review.proof(db,args.id) if cmd=='proof' else review.board(db)
    if cmd in ('agents','map'):
        from omega import views
        return views.agents(db,cfg) if cmd=='agents' else views.code_map(root,args.query)
    if cmd=='status':return diagnostics.status(db,cfg)
    if cmd=='doctor':return diagnostics.doctor(db,cfg)
    if cmd=='gpu':return resources.telemetry()
    if cmd=='providers':
        if args.revalidated:
            with mutex(),tx(db):health.update(db,cfg,args.revalidated,'UNKNOWN')
        return diagnostics.providers(db,cfg)
    if cmd=='backup':
        with mutex():return backup.backup(db,root)
    if cmd in ('inventory','models','skills','capabilities'):
        if args.refresh or cmd=='inventory' or not db.execute('SELECT 1 FROM capabilities').fetchone():
            registry.refresh(db,cfg)
        if cmd=='inventory' and not args.type:
            return {'categories':dict(db.execute('SELECT type,count(*) FROM capabilities GROUP BY type')),
                    'skills_by_origin':dict(db.execute("SELECT source,count(*) FROM capabilities WHERE type='skill' GROUP BY source")),
                    'details':'capabilities --type skill | agent | model | engine | mcp | tool | executable'}
        kind={'models':'model','skills':'skill'}.get(cmd,args.type)
        data=rows(db,'SELECT * FROM capabilities WHERE ? IS NULL OR type=? ORDER BY id',kind,kind)
        for d in data:d['metadata']=json.loads(d.pop('metadata_json'))
        if cmd=='skills' and getattr(args,'find',None) is not None:
            from omega.skill_catalog import lookup
            return lookup(data,args.find)
        return data
    if cmd in ('tasks','queue'):
        return rows(db,"SELECT id,mode,status,created_at,updated_at,spent_ms FROM tasks "+
            ("WHERE status NOT IN ('COMPLETED','CANCELLED','FAILED') " if cmd=='queue' else '')+'ORDER BY rowid DESC LIMIT 100')
    key=tasks.get(db,args.id)['id'] if args.id else None
    if cmd=='events':
        return rows(db,'SELECT * FROM events WHERE ? IS NULL OR task_id=? ORDER BY rowid DESC LIMIT 100',key,key)
    if cmd=='recover':
        if args.resolve and not key:raise Blocked('explicit_task_required')
        with mutex():return recovery.reconcile(db,key,args.resolve,root)
    if cmd=='resume':
        with tx(db):
            spec=json.loads(tasks.get(db,key)['policy_snapshot'])
            if set(args.included)-set(spec['included']):raise Blocked('cannot_expand_scope')
            if args.included:tasks.approval(db,key,'renew','approved',args.included)
        controller.dispatch(db,root,cfg,key,args.included)
    elif cmd=='cancel':tasks.cancel(db,key)
    elif cmd=='verify':
        if args.accept and tasks.get(db,key)['status']=='VERIFYING':
            # Acceptance is a claim that this exact answer was read.
            cp=tasks.latest(db,key)
            opened=(getattr(args,'opened',None) or '').lower()
            if not (cp and len(opened)>=12 and cp['artifact_hash'].startswith(opened)):
                raise Blocked('open_this_answer_before_accepting')
        verification.verify(db,root,key,args.accept)
    elif cmd=='inspect':
        return {**summary(db,key),'policy':json.loads(tasks.get(db,key)['policy_snapshot']),
                'attempts':rows(db,'SELECT * FROM attempts WHERE task_id=?',key),
                'verification':rows(db,'SELECT * FROM verifications WHERE task_id=?',key)}
    elif cmd=='result':
        cp=tasks.latest(db,key)
        if not cp:raise Blocked('no_result')
        return {'id':key,'output':checkpoints.read(root,cp['state_ref'],cp['artifact_hash']),'artifact_sha256':cp['artifact_hash']}
    data=summary(db,key)
    if cmd=='resume' and data['result_available']:
        cp=tasks.latest(db,key)
        data['output']=checkpoints.read(root,cp['state_ref'],cp['artifact_hash'])
        data['artifact_sha256']=cp['artifact_hash']
    return data

def human_status(data):
    gpu=data['resources_mib']
    parts=['OMEGA 4.1   |   Windows   |   foreground',
           'Available memory   GPU {} / {} MiB   RAM {} MiB   Commit {} MiB'.format(
                 gpu['vram'],gpu['gpu_total'],gpu['ram'],gpu['commit']),
           'Ollama resident models   '+str(gpu['resident']),
           'Tasks   '+('   '.join(f'{k} {v}' for k,v in data['tasks'].items()) or 'none'),
           'Inventory   '+('   '.join(f'{k} {v}' for k,v in data['registry'].items()) or 'use inventory to refresh')]
    for provider in data['providers']:
        status=provider['block'] or ('installed' if provider['installed'] else 'missing')
        parts.append('  {:12} {:24} {}'.format(provider['adapter'],status,provider['authentication']))
    parts.append('Live quota unknown. Cloud routes require per-run confirmation.')
    parts.append('Commands   doctor | inventory | run --help | queue | recover | status --json')
    return '\n'.join(parts)

def main(argv=None):
    db=None
    try:
        cfg=config.load()
        argv=list(sys.argv[1:] if argv is None else argv)
        raw=argv in (['status','--json'],['--json'])
        if raw:argv=['status']
        if not argv and sys.stdin.isatty() and sys.stdout.isatty():argv=['code']
        args=parser(cfg).parse_args(argv)
        db=connect()
        if args.cmd=='desk':
            from omega.desk import launch
            return launch(config.ROOT,cfg,db)
        if args.cmd=='web':
            from omega.web import launch
            return launch(config.ROOT,cfg)
        if args.cmd=='code':
            from omega.code.tui import launch
            return launch(config.ROOT,cfg,db,args.cwd,args.engine,args.mode,args.prompt,args.resume)
        if args.cmd in ('shell','chat','vessel'):
            from omega.vessel import launch
            return launch(config.ROOT,cfg,db,args.preview)
        result=execute(args,config.ROOT,cfg,db)
        if not raw and args.cmd in (None,'status'):print(human_status(result))
        else:print(json.dumps(result,indent=2,ensure_ascii=True))
        if isinstance(result,dict) and args.cmd in ('run','resume','verify','cancel'):
            status=result.get('status')
            if status=='FAILED':return 1
            if status and status not in ('COMPLETED','CANCELLED'):return 3
        return 0
    except Blocked as exc:
        print(json.dumps({'blocked':str(exc)}),file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print('Interrupted. Run omega recover to reconcile any outstanding attempts.',file=sys.stderr)
        return 130
    except (ValueError,KeyError,TypeError,sqlite3.Error,OSError,RuntimeError) as exc:
        print(json.dumps({'error':type(exc).__name__,'action':'Check configuration, permissions and doctor before retrying.'}),file=sys.stderr)
        return 1
    finally:
        if db:db.close()
