from omega.types import now,uid,encode,Blocked,TERMINAL,ACTIVE,IDLE
from omega.database import tx
from omega.events import emit
from omega import checkpoints
import hashlib,json

def get(db,key):
    if not key or any(c not in 'abcdef1234567890-' for c in key):
        raise Blocked('invalid_id')
    if len(key)<4:raise Blocked('task_id_too_short')
    matches=db.execute("SELECT * FROM tasks WHERE id LIKE ? LIMIT 2",(key+'%',)).fetchall()
    if len(matches)!=1: raise Blocked('task_missing_or_ambiguous')
    return dict(matches[0])

def approval(db,key,operation,decision,scope):
    digest=hashlib.sha256(encode(scope).encode()).hexdigest()
    db.execute('INSERT INTO approvals VALUES(?,?,?,?,?,?)',(uid(),key,operation,digest,decision,now()))
    emit(db,key,'approval.recorded',operation=operation,decision=decision)

def create(db,root,prompt,spec):
    key=uid()
    ref,digest=checkpoints.save(root,prompt)
    stamp=now()
    with tx(db):
        db.execute("""INSERT INTO tasks(id,project_id,objective_ref,objective_hash,mode,status,policy_snapshot,created_at,updated_at)
                     VALUES(?,'general',?,?,?,'CREATED',?,?,?)""",(key,ref,digest,spec['mode'],encode(spec),stamp,stamp))
        emit(db,key,'task.created',mode=spec['mode'],classification=spec['classification'])
        change(db,key,'VALIDATED')
        if spec['included']:
            approval(db,key,'included_only','approved',dict(spec,objective_hash=digest))
        change(db,key,'QUEUED')
    return key

def change(db,key,status,reason=None):
    before=get(db,key)['status']
    if before in TERMINAL: raise Blocked('task_terminal')
    transitions={
      'CREATED':{'VALIDATED'},'VALIDATED':{'QUEUED'},
      'RUNNING':{'VERIFYING','CANCEL_REQUESTED','RECOVERY_REQUIRED','CANCELLED','FAILED'}|IDLE,
      'CANCEL_REQUESTED':{'RECOVERY_REQUIRED','CANCELLED'},
      'VERIFYING':{'COMPLETED','FAILED','CANCELLED','RECOVERY_REQUIRED'},
      'RECOVERY_REQUIRED':{'CANCELLED','PAUSED','FAILED'}}
    allowed=transitions.get(before,{'RUNNING','CANCELLED','FAILED'}|IDLE if before in IDLE else set())
    if status not in allowed: raise Blocked('invalid_transition')
    db.execute('UPDATE tasks SET status=? WHERE id=?',(status,key))
    emit(db,key,'task.'+status.lower(),previous=before,reason=reason)

def cancel(db,key):
    with tx(db):
        state=get(db,key)['status']
        if state=='CANCEL_REQUESTED':return
        if state in ACTIVE or state=='RECOVERY_REQUIRED':
            db.execute('UPDATE tasks SET cancel_requested=1 WHERE id=?',(key,))
            if state in ACTIVE: change(db,key,'CANCEL_REQUESTED')
            else: emit(db,key,'task.cancel_requested')
        else: change(db,key,'CANCELLED')

def latest(db,key):
    return db.execute('SELECT * FROM checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1',(key,)).fetchone()

def checkpoint(db,key,attempt,ref,digest):
    seq=emit(db,key,'checkpoint.saved',attempt=attempt,digest=digest)
    db.execute('INSERT INTO checkpoints VALUES(?,?,?,?,?,?,?)',(uid(),key,attempt,seq,ref,digest,now()))
