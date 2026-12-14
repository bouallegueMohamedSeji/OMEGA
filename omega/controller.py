"""One foreground task per controller. The transaction never spans an external call."""
import time,json,os,subprocess
from omega import tasks,scheduler,health,policy,routing,resources,checkpoints,verification,recovery,windows_jobs as win
from omega.adapters import base,deterministic,antigravity
from omega.redaction import looks_sensitive
from omega.database import tx,rows
from omega.events import emit
from omega.types import uid,now,encode,Blocked,LOCAL,CLOUD,IDLE

REJECTED={'AUTH_REQUIRED','MODEL_UNAVAILABLE','QUOTA_EXHAUSTED','BILLING_REQUIRED','RATE_LIMITED'}
RESOURCE={'existing_residency','external_renderer','gpu_busy','telemetry_missing','gpu_pressure',
          'ram_pressure','commit_pressure','vram_pressure','ram_headroom','vram_headroom','commit_headroom'}

def model_label(cfg,name,spec):
    """The concrete model an attempt used, for provenance and routing statistics."""
    if name=='deterministic':return None
    if name in LOCAL:return cfg['resources']['models'][spec['model']]['tag']
    if name=='agy':return antigravity.model_name(cfg['providers'][name],cfg['modes'][spec['mode']]['effort'])
    return cfg['providers'][name]['model']

def claim(db,key,name,spec,model=None):
    aid=uid()
    with tx(db):
        t=tasks.get(db,key)
        if t['status'] not in IDLE:raise Blocked('task_not_dispatchable')
        resource='gpu' if name in LOCAL else 'worker'
        scheduler.acquire(db,key,resource)
        tasks.change(db,key,'RUNNING')
        db.execute("""INSERT INTO attempts(id,task_id,adapter_id,status,started_at,model)
                      VALUES(?,?,?,'started',?,?)""",(aid,key,name,now(),model))
        db.execute('INSERT INTO effects VALUES(?,?,?,?,?,NULL)',(uid(),aid,key+':'+aid,
            'pure' if name=='deterministic' else 'opaque','intent'))
        emit(db,key,'attempt.started',attempt=aid,adapter=name)
    return aid

def pause(db,key,state,why):
    with tx(db):
        if tasks.get(db,key)['status'] in IDLE:tasks.change(db,key,state,why)
    return tasks.get(db,key)['status']

def attempt(db,root,cfg,key,spec,prompt,name,budget):
    args=None
    if name!='deterministic':args=base.build(name,spec,cfg,prompt)
    started=time.monotonic()
    monitor=scheduler.Monitor(db,key,cfg['resources'],spec['model'] if name in LOCAL else None,name)
    aid=claim(db,key,name,spec,model_label(cfg,name,spec))
    identity=[]
    def register(pid,stamp):
        identity.extend([pid,stamp])
        with tx(db):
            db.execute('UPDATE attempts SET process_id=?,process_created_at=? WHERE id=?',(pid,stamp,aid))
            emit(db,key,'attempt.contained',attempt=aid)
    result=reason=retry=None
    uncertain=False
    try:
        if name=='deterministic':
            result=encode(deterministic.execute(spec['tool'],prompt))
        else:
            work=root/'state'/'work'/aid
            work.mkdir(parents=True)
            code,out,err,stop=win.managed(*args,work,aid,budget,register,monitor,
                        cfg['omega']['output_bytes'],cfg['omega']['cancel_grace_seconds'])
            result,reason,retry=base.normalize(name,code,out,err,stop)
            uncertain=bool(reason and name in CLOUD and reason not in REJECTED)
            if name=='ollama' and reason and reason not in RESOURCE:uncertain=True
    except Blocked as error:
        reason=str(error)
        uncertain=reason=='cleanup_uncertain'
    except KeyboardInterrupt:
        reason='cancelled'
        uncertain=name in CLOUD or name=='ollama'
    except (ValueError,OverflowError,RecursionError,OSError,subprocess.SubprocessError):
        reason='invalid_input' if name=='deterministic' else 'worker_error'
        uncertain=bool(identity and name in CLOUD+('ollama',))
    if identity and not win.gone(aid,*identity):
        reason='cleanup_uncertain'
        uncertain=True
    saved=checkpoints.save(root,result) if result and not reason else None
    duration=int(1000*(time.monotonic()-started))
    with tx(db):
        t=tasks.get(db,key)
        cancelled=t['cancel_requested'] or reason=='cancelled'
        if cancelled and name in CLOUD+('ollama',) and not saved:uncertain=True
        if cancelled:
            db.execute('UPDATE tasks SET cancel_requested=1 WHERE id=?',(key,))
        effect='uncertain' if uncertain else ('verified_exit' if saved else 'stopped')
        db.execute('UPDATE effects SET status=?,evidence_ref=? WHERE attempt_id=?',(effect,saved[0] if saved else None,aid))
        db.execute('UPDATE attempts SET status=?,ended_at=?,reason=? WHERE id=?',(effect,now(),reason,aid))
        db.execute('UPDATE tasks SET spent_ms=spent_ms+? WHERE id=?',(duration,key))
        db.execute('INSERT INTO measurements VALUES(?,?,?,?,?,?,?,?,?)',
            (uid(),name,spec['tool'] or spec['mode'],None if saved else 0,duration,None,monitor.peak_ram,monitor.peak_vram,aid))
        emit(db,key,'attempt.finished',adapter=name,attempt=aid,duration_ms=duration,reason=reason)
        if reason!='cleanup_uncertain':scheduler.release(db,key)
        if name in CLOUD and (saved or reason in REJECTED or reason=='NETWORK_UNAVAILABLE'):
            # Every rejection expires, so a misread error cannot block a provider indefinitely.
            delay=(retry if retry is not None else 2) if reason=='RATE_LIMITED' else (60 if reason=='NETWORK_UNAVAILABLE' else (3600 if reason else None))
            health.update(db,cfg,name,reason or 'AVAILABLE',delay)
        if saved:
            tasks.checkpoint(db,key,aid,*saved)
            if name!='deterministic' and looks_sensitive(result):emit(db,key,'output.flagged_sensitive',attempt=aid)
        if uncertain:state='RECOVERY_REQUIRED'
        elif cancelled:state='CANCELLED'
        elif saved:state='VERIFYING'
        elif reason=='invalid_input':state='FAILED'
        elif reason in RESOURCE:state='WAITING_RESOURCE'
        elif reason=='RATE_LIMITED':state='RETRY_WAIT'
        else:state='PAUSED'
        tasks.change(db,key,state,reason)
    if state=='VERIFYING':
        try:verification.verify(db,root,key)
        except Blocked as e:
            if str(e)!='no_result_to_verify':raise  # cancelled between the attempt and its check
    return tasks.get(db,key)['status'],reason,retry

def dispatch(db,root,cfg,key,confirmed=()):
    with win.mutex() as abandoned:
        recovery.reconcile(db,root=root)
        task=tasks.get(db,key)
        if task['status'] not in IDLE:raise Blocked('task_not_dispatchable')
        spec=json.loads(task['policy_snapshot'])
        prompt=checkpoints.read(root,task['objective_ref'],task['objective_hash'])
        policy.validate(spec,prompt,cfg)
        limits=cfg['omega']
        start=time.monotonic()
        initial_spent=task['spent_ms']/1000
        options=routing.choices(db,spec,cfg)
        previous=rows(db,'SELECT adapter_id,reason FROM attempts WHERE task_id=?',key)
        used={a['adapter_id'] for a in previous}
        waits=[]
        for entry in options:
            name=entry['adapter']
            if entry['blocked']:
                waits.append(entry['blocked'])
                continue
            if name in CLOUD and name not in confirmed:
                waits.append('renew_included_confirmation')
                continue
            if name not in used and len(used)>=limits['max_candidates']:continue
            count=sum(a['adapter_id']==name for a in previous)
            if count>limits['transient_retries']:continue
            if name in LOCAL:
                why=resources.admission(resources.telemetry(),cfg['resources'],spec['model'])
                if why:
                    waits.append(why)
                    with tx(db):emit(db,key,'resource.contention_detected',reason=why)
                    continue
            used.add(name)
            while count<=limits['transient_retries']:
                elapsed=time.monotonic()-start
                remaining=limits['task_seconds']-initial_spent-elapsed
                if remaining<1:return pause(db,key,'FAILED','budget_exhausted')
                if tasks.get(db,key)['status'] not in IDLE:return tasks.get(db,key)['status']
                try:
                    state,why,delay=attempt(db,root,cfg,key,spec,prompt,name,min(remaining,limits['attempt_seconds']))
                except Blocked as ex:
                    if str(ex) in ('not_installed','weight_not_verified','local_context_budget'):
                        waits.append(str(ex))
                        break
                    raise
                count+=1
                if state not in IDLE:return state
                waits.append(why)
                if state!='RETRY_WAIT' or count>limits['transient_retries']:break
                seconds=max(2**count,delay or 0)
                if seconds>15 or seconds>=remaining:break
                end=time.monotonic()+seconds
                while time.monotonic()<end:
                    if tasks.get(db,key)['status']!='RETRY_WAIT':return tasks.get(db,key)['status']
                    time.sleep(.15)
                if health.blocked(db,cfg,name):break
        if used and all(sum(1 for a in db.execute('SELECT adapter_id FROM attempts WHERE task_id=?',(key,)) if a[0]==n)>limits['transient_retries'] for n in used) and not any(x['adapter'] not in used and not x['blocked'] for x in options):
            return pause(db,key,'FAILED','attempt_limit')
        if not waits:return pause(db,key,'FAILED','attempt_limit')
        resource=next((r for r in waits if r in RESOURCE),None)
        if resource:return pause(db,key,'WAITING_RESOURCE',resource)
        if 'RATE_LIMITED' in waits:return pause(db,key,'RETRY_WAIT','RATE_LIMITED')
        return pause(db,key,'WAITING_APPROVAL' if any(x in waits for x in ('renew_included_confirmation','BILLING_REQUIRED','included_usage_unconfirmed')) else 'PAUSED',waits[-1])
