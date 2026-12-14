"""Windows foreground ownership. A gate blocks child launch until job assignment."""
import ctypes as c
from ctypes import wintypes as w
import json,sys,subprocess,threading,time,os
from contextlib import contextmanager
from pathlib import Path

if __name__=='__main__' and sys.argv[1:]==['--gate']:
    request=sys.stdin.buffer.read()
    if not request: sys.exit(125)
    args,body=json.loads(request)
    child=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=sys.stdout.buffer,stderr=sys.stderr.buffer,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    child.communicate(body.encode('utf-8'))
    sys.exit(child.returncode if 0<=child.returncode<126 else 125)

from omega.types import Blocked

k=c.WinDLL('kernel32',use_last_error=True)
for fn in ('CreateJobObjectW','OpenJobObjectW','CreateMutexW','OpenProcess'):
    getattr(k,fn).restype=w.HANDLE
HANDLE=w.HANDLE
def process_stamp(pid):
    handle=HANDLE(k.OpenProcess(0x1000,False,pid))
    if not handle:
        return None if c.get_last_error()==87 else 'unknown'
    try:
        times=(c.c_uint64*4)()
        if not k.GetProcessTimes(handle,*[c.byref(times,i*8) for i in range(4)]):return 'unknown'
        return str(times[0])
    finally:k.CloseHandle(handle)

@contextmanager
def mutex(name='Omega.V41.dispatch'):
    handle=HANDLE(k.CreateMutexW(None,False,'Global\\'+name))
    if not handle: raise Blocked('mutex_unavailable')
    rc=k.WaitForSingleObject(handle,0)
    try:
        if rc not in (0,128):raise Blocked('worker_busy')
        yield rc==128
    finally:
        if rc in (0,128):k.ReleaseMutex(handle)
        k.CloseHandle(handle)

class Basic(c.Structure):
    _fields_=[('proc',c.c_longlong),('job',c.c_longlong),('flags',w.DWORD),
              ('minimum',c.c_size_t),('maximum',c.c_size_t),('active',w.DWORD),
              ('affinity',c.c_size_t),('priority',w.DWORD),('scheduling',w.DWORD)]
class Extended(c.Structure):
    _fields_=[('basic',Basic),('io',c.c_ulonglong*6),('sizes',c.c_size_t*4)]
class Accounting(c.Structure):
    _fields_=[('times',c.c_longlong*4),('faults',w.DWORD),('total',w.DWORD),
              ('active',w.DWORD),('terminated',w.DWORD)]

def job_name(attempt):
    return 'Global\\Omega.V41.job.'+attempt

def empty(handle):
    stats=Accounting()
    return bool(k.QueryInformationJobObject(handle,1,c.byref(stats),c.sizeof(stats),None)) and stats.active==0

def exited(pid):
    """True once the process has terminated, even if its object (and creation time) is still readable."""
    handle=HANDLE(k.OpenProcess(0x00100000,False,pid))  # SYNCHRONIZE
    if not handle:return c.get_last_error()==87
    try:return k.WaitForSingleObject(handle,0)==0
    finally:k.CloseHandle(handle)

def gone(attempt,pid,stamp,settle=2.0):
    if pid:
        current=process_stamp(pid)
        if current=='unknown' or (current==stamp and not exited(pid)):return False
    handle=HANDLE(k.OpenJobObjectW(4,False,job_name(attempt)))
    if not handle:return c.get_last_error()==2
    try:
        # Termination is asynchronous; give the job's last process a moment to leave.
        end=time.monotonic()+settle
        while not empty(handle):
            if time.monotonic()>=end:return False
            time.sleep(.05)
        return True
    finally:k.CloseHandle(handle)

def managed(args,body,cwd,attempt,timeout,register,monitor,limit=2097152,grace=3):
    """Bound combined output. Never forward raw stderr to diagnostics or logs."""
    c.set_last_error(0)
    job=HANDLE(k.CreateJobObjectW(None,job_name(attempt)))
    if not job:raise Blocked('job_unavailable')
    if c.get_last_error()==183:
        k.CloseHandle(job)
        raise Blocked('duplicate_job')
    p=None
    try:
        settings=Extended()
        settings.basic.flags=0x2000
        if not k.SetInformationJobObject(job,9,c.byref(settings),c.sizeof(settings)):
            raise Blocked('containment_unavailable')
        env={key:value for key,value in os.environ.items() if key.upper() in {
            'SYSTEMROOT','WINDIR','TEMP','TMP','USERPROFILE','HOMEDRIVE','HOMEPATH','APPDATA','LOCALAPPDATA',
            'PROGRAMDATA','PROGRAMFILES','PROGRAMFILES(X86)','COMSPEC','PATHEXT','PATH','PROCESSOR_ARCHITECTURE',
            'NUMBER_OF_PROCESSORS','USERNAME','USERDOMAIN','COMPUTERNAME','PUBLIC','ALLUSERSPROFILE'}}
        env.update(NO_COLOR='1',PYTHONUTF8='1')
        p=subprocess.Popen([sys.executable,'-I','-B',str(Path(__file__).resolve()),'--gate'],
            cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW)
        if not k.AssignProcessToJobObject(job,HANDLE(int(p._handle))):raise Blocked('job_assignment_failed')
        stamp=process_stamp(p.pid)
        if stamp in (None,'unknown'):raise Blocked('process_identity_unknown')
        register(p.pid,stamp)
        reason=monitor()
        if reason:raise Blocked(reason)
        output,err=bytearray(),bytearray()
        overflow=threading.Event()
        def pump(stream,buf):
            try:
                while chunk:=stream.read1(16384):
                    if len(buf)+len(chunk)>limit:
                        overflow.set()
                        return
                    buf.extend(chunk)
            except (ValueError,OSError):pass
        readers=[threading.Thread(target=pump,args=(stream,buf),daemon=True)
                 for stream,buf in ((p.stdout,output),(p.stderr,err))]
        for t in readers:t.start()
        end=time.monotonic()+timeout
        p.stdin.write(json.dumps([args,body]).encode())
        p.stdin.close()
        reason=None
        while p.poll() is None:
            reason='output_limit' if overflow.is_set() else ('timeout' if time.monotonic()>=end else monitor())
            if reason:
                if reason=='cancelled':
                    try:p.wait(timeout=grace)
                    except subprocess.TimeoutExpired:pass
                break
            time.sleep(.15)
        if not empty(job): k.TerminateJobObject(job,1)
        p.wait(timeout=5)
        for t in readers:t.join(2)
        if not empty(job) or any(t.is_alive() for t in readers):raise Blocked('cleanup_uncertain')
        if overflow.is_set():reason='output_limit'
        return p.returncode,output.decode('utf-8','replace'),err.decode('utf-8','replace'),reason
    finally:
        k.CloseHandle(job)
        if p:
            if p.poll() is None:
                try:p.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=3)
            for stream in (p.stdin,p.stdout,p.stderr):
                if stream and not stream.closed:stream.close()
