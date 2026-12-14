from omega.resources import admission,telemetry
from omega.windows_jobs import process_stamp
from omega.types import uid,now,Blocked
from omega.events import emit
import os,time

def acquire(db,key,resource):
    if db.execute("SELECT 1 FROM resource_leases WHERE status='held'").fetchone():
        raise Blocked('outstanding_lease')
    db.execute('INSERT INTO resource_leases VALUES(?,?,?,?,?,?,?)',
               (uid(),key,resource,os.getpid(),process_stamp(os.getpid()),now(),'held'))
    emit(db,key,'resource.acquired',resource=resource)

def release(db,key):
    if db.execute("UPDATE resource_leases SET status='released' WHERE task_id=? AND status='held'",(key,)).rowcount:
        emit(db,key,'resource.released')

class Monitor:
    def __init__(self,db,key,cfg,model,engine):
        self.db,self.key,self.cfg,self.model,self.engine=db,key,cfg,model,engine
        self.next_check=0
        self.peak_vram=None
        self.peak_ram=None
    def __call__(self):
        if self.db.execute('SELECT cancel_requested FROM tasks WHERE id=?',(self.key,)).fetchone()[0]:
            return 'cancelled'
        if self.model and time.monotonic()>=self.next_check:
            data=telemetry()
            running=self.next_check!=0
            self.next_check=time.monotonic()+self.cfg['poll_seconds']
            if data['vram'] is not None:
                self.peak_vram=max(self.peak_vram or 0,data['gpu_total']-data['vram'])
            return admission(data,self.cfg,self.model,running,self.engine)
        return None
