import json
from omega.types import uid,now,Blocked
from omega.database import tx
from omega import tasks,checkpoints
from omega.events import emit

def check(output,kind):
    if not output.strip():return False
    if kind=='json':
        def reject_constant(value):raise ValueError('invalid constant')
        try: parsed=json.loads(output,parse_constant=reject_constant)
        except (ValueError,RecursionError):return False
        return isinstance(parsed,(dict,list))
    return kind in ('text','deterministic')

def verify(db,root,key,accept=False):
    with tx(db):
        task=tasks.get(db,key)
        cp=tasks.latest(db,key)
        if not cp or task['status'] not in ('VERIFYING','COMPLETED'): raise Blocked('no_result_to_verify')
        out=checkpoints.read(root,cp['state_ref'],cp['artifact_hash'])
        spec=json.loads(task['policy_snapshot'])
        kind='deterministic' if spec['tool'] else spec['expect']
        ok=check(out,kind)
        if kind=='deterministic':
            from omega.adapters.deterministic import execute
            from omega.types import encode
            source=checkpoints.read(root,task['objective_ref'],task['objective_hash'])
            ok=ok and out==encode(execute(spec['tool'],source))
        final=ok and (kind=='deterministic' or accept)
        state='accepted' if final else ('structure_passed' if ok else 'failed')
        if task['status']=='COMPLETED':
            return 'accepted' if ok else 'failed'
        if accept and ok: tasks.approval(db,key,'result','accepted',cp['artifact_hash'])
        db.execute('INSERT INTO verifications VALUES(?,?,?,?,?,?,?)',
                   (uid(),key,cp['attempt_id'],kind,state,cp['state_ref'],now()))
        emit(db,key,'verification.'+state,kind=kind)
        if final or not ok:
            db.execute('UPDATE measurements SET success=? WHERE attempt_id=?',(int(final),cp['attempt_id']))
            tasks.change(db,key,'COMPLETED' if final else 'FAILED',state)
        return state
