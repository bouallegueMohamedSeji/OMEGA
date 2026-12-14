from omega import windows_jobs as win,tasks,scheduler
from omega.events import emit
from omega.types import now,Blocked
from omega.database import tx,rows
from omega import config

def reconcile(db,key=None,decision=None,root=None):
    report=[]
    with tx(db):
        pending=rows(db,"SELECT * FROM tasks WHERE status IN ('RUNNING','CANCEL_REQUESTED','RECOVERY_REQUIRED')")
        for task in pending:
            t=task['id']
            if key and t!=key:continue
            attempt=db.execute('SELECT * FROM attempts WHERE task_id=? ORDER BY rowid DESC LIMIT 1',(t,)).fetchone()
            if not attempt or not win.gone(attempt['id'],attempt['process_id'],attempt['process_created_at'],settle=0):  # never wait while holding the write lock
                report.append({'task':t,'reason':'worker_may_be_alive'})
                continue
            e=db.execute('SELECT * FROM effects WHERE attempt_id=?',(attempt['id'],)).fetchone()
            if not e:raise Blocked('effect_missing')
            scheduler.release(db,t)
            if task['status']!='RECOVERY_REQUIRED':
                from datetime import datetime,timezone
                age=(datetime.now(timezone.utc)-datetime.fromisoformat(attempt['started_at'])).total_seconds()
                db.execute('UPDATE tasks SET spent_ms=spent_ms+? WHERE id=?',(int(max(0,min(600,age))*1000),t))
                db.execute("UPDATE attempts SET status='interrupted',ended_at=? WHERE id=?",(now(),attempt['id']))
                db.execute("UPDATE effects SET status='uncertain' WHERE id=?",(e['id'],))
                tasks.change(db,t,'RECOVERY_REQUIRED','interrupted')
            safe=e['effect_class']=='pure' or decision=='safe'
            if decision:
                tasks.approval(db,t,'reconcile',decision,attempt['id'])
            if decision=='abandon' or safe:
                db.execute("UPDATE effects SET status=? WHERE id=?",('abandoned' if decision=='abandon' else 'reconciled',e['id']))
                state='CANCELLED' if task['cancel_requested'] or decision=='abandon' else 'PAUSED'
                tasks.change(db,t,state,'reconciled')
                emit(db,t,'recovery.reconciled',attempt=attempt['id'])
            report.append({'task':t,'status':tasks.get(db,t)['status']})
    if root:report+=finish_verifying(db,root,key)
    return report

def finish_verifying(db,root,key=None):
    """A crash after VERIFYING was committed leaves an unchecked checkpoint. Check it now."""
    from omega import verification
    report=[]
    for t in [r['id'] for r in rows(db,"SELECT id FROM tasks WHERE status='VERIFYING'")]:
        if key and t!=key:continue
        cp=tasks.latest(db,t)
        if not cp or db.execute('SELECT 1 FROM verifications WHERE task_id=? AND attempt_id=?',(t,cp['attempt_id'])).fetchone():
            continue
        try:report.append({'task':t,'verification':verification.verify(db,root,t),'status':tasks.get(db,t)['status']})
        except (ValueError,OSError,Blocked) as e:report.append({'task':t,'error':str(e) if isinstance(e,Blocked) else type(e).__name__})
    return report
