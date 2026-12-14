import subprocess,sys,time,uuid
from tests import Case,Path
from omega import windows_jobs as jobs
from omega.types import uid,Blocked
from omega.config import ROOT

FIX=str(Path(__file__).resolve().parent/'fixtures/mock_agent.py')
def run(*args):return subprocess.check_output([sys.executable,'-B','-c',*args],text=True,cwd=ROOT).strip()

class Windows(Case):
    def test_r05_mutex(self):
        name='Omega.test.'+uid()
        with jobs.mutex(name):
            code="""from omega.windows_jobs import mutex
from omega.types import Blocked
import sys
try:
    with mutex(sys.argv[1]):print('bad')
except Blocked:print('busy')"""
            self.assertEqual('busy',run(code,name))
        handle=jobs.HANDLE(jobs.k.CreateMutexW(None,False,'Global\\'+name))
        try:
            run('import os,sys;from omega.windows_jobs import mutex;m=mutex(sys.argv[1]);m.__enter__();os._exit(0)',name)
            with jobs.mutex(name) as abandoned:self.assertTrue(abandoned)
        finally:jobs.k.CloseHandle(handle)
    def test_r01_crash_owns_grandchild(self):
        # Hard exit from the test dispatcher after the contained fixture reports its child's PID.
        code="""import os,sys,subprocess
from omega.windows_jobs import managed
from pathlib import Path
from omega.types import uid
def monitor():
    import time
    if (Path.cwd()/'child.pid').exists():os._exit(47)
def register(pid,stamp):print(pid,flush=True)
managed([sys.executable,'-B','-c',"import subprocess,sys,time,pathlib;p=subprocess.Popen([sys.executable,'-B','-c','import time;time.sleep(15)']);pathlib.Path('child.pid').write_text(str(p.pid));time.sleep(15)"],'',Path.cwd(),uid(),6,register,monitor)"""
        script='import sys;sys.path.insert(0,'+repr(str(ROOT))+');'+code
        p=subprocess.run([sys.executable,'-I','-B','-c',script],cwd=self.root,timeout=12,capture_output=True,text=True)
        self.assertEqual(p.returncode,47,p.stderr)
        for pid in [int(p.stdout.strip()),int((self.root/'child.pid').read_text())]:
            for i in range(25):
                if jobs.process_stamp(pid) is None:break
                time.sleep(.1)
            self.assertIsNone(jobs.process_stamp(pid))
    def test_success(self):
        receipt=[]
        result=jobs.managed([sys.executable,'-B',FIX,'ok'],'',self.root,uid(),8,lambda *x:receipt.extend(x),lambda:None)
        self.assertEqual(result[0],0)
        self.assertIn('"ok"',result[1])
        self.assertEqual(2,len(receipt))
    def test_timeout(self):
        r=jobs.managed([sys.executable,'-B',FIX,'sleep'],'',self.root,uid(),.4,lambda *x:None,lambda:None)
        self.assertEqual('timeout',r[3])
    def test_flood(self):
        r=jobs.managed([sys.executable,'-B',FIX,'flood'],'',self.root,uid(),3,lambda *x:None,lambda:None,1024)
        self.assertEqual('output_limit',r[3])


from unittest import TestCase
import json


class Streaming(TestCase):
    def test_lines_roundtrip_and_tree_dies_on_close(self):
        import queue, sys, textwrap
        from omega import windows_jobs as win
        script = textwrap.dedent('''
            import sys, subprocess, json
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            print(json.dumps({"grandchild": child.pid}), flush=True)
            for line in sys.stdin:
                sys.stdout.write("echo " + line); sys.stdout.flush()
        ''')
        proc = win.spawn([sys.executable, '-I', '-c', script], cwd='.')
        grandchild = json.loads(proc.line(timeout=20))['grandchild']
        proc.send('café   one line\n'.encode('utf-8'))
        self.assertEqual('echo café   one line', proc.line(timeout=20).decode('utf-8'))
        proc.close()
        self.assertTrue(win.exited(grandchild))  # kill-on-close took the whole tree
        self.assertFalse(proc.alive())
