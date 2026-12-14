"""End-to-end smoke tests using a throwaway copy of the launcher and a new journal."""
from tests import Case,Path,shutil,json,sys
from omega.config import ROOT
import subprocess,sqlite3

class Launcher(Case):
    def setUp(self):
        super().setUp()
        for d in ['omega','schemas','migrations']:
            shutil.copytree(ROOT/d,self.root/d)
        for f in ['omega.cmd','omega.ps1']:shutil.copyfile(ROOT/f,self.root/f)
    def launch(self,*args,rc=0,stdin=None):
        p=subprocess.run([sys.executable,'-I','-B',str(self.root/'omega/__main__.py'),*args],
            text=True,input=stdin,capture_output=True,timeout=20)
        self.assertEqual(rc,p.returncode,p.stderr)
        return json.loads(p.stdout if rc!=2 else p.stderr)
    def test_lifecycle(self):
        task=self.launch('run','alpha beta','--tool','stats','--mode','offline','--enqueue',rc=3)
        self.assertEqual(task['status'],'QUEUED')
        key=task['id']
        self.assertEqual(self.launch('resume',key)['status'],'COMPLETED')
        self.assertEqual(json.loads(self.launch('result',key)['output'])['words'],2)
        self.assertEqual(self.launch('queue'),[])
        self.assertEqual(self.launch('resume',key,rc=2)['blocked'],'task_not_dispatchable')
    def test_reference_schema_columns(self):
        for name,table in [('task','tasks'),('event','events'),('checkpoint','checkpoints'),('capability','capabilities')]:
            schema=json.loads((self.root/'schemas'/f'{name}.schema.json').read_text())
            self.assertEqual(set(schema['properties']),{row[1] for row in self.db.execute('PRAGMA table_info('+table+')')})
    def test_no_queue_on_preview(self):
        self.launch('run','alpha','--tool','stats','--dry-run')
        self.assertEqual(self.launch('tasks'),[])
    def test_piped_json(self):
        r=self.launch('run','-','--mode','offline','--tool','json',stdin='{"value":2}')
        self.assertEqual(json.loads(r['output'])['canonical']['value'],2)
    def test_whole_approved_workflow(self):
        from unittest.mock import patch
        from omega import controller
        mock_agent=ROOT/'tests/fixtures/mock_agent.py'
        t=self.cloud('claude')
        with patch('omega.controller.base.build',return_value=([sys.executable,'-B',str(mock_agent),'claude'],'')):
            self.assertEqual(self.dispatch(t,['claude']),'VERIFYING')
        read=self.launch('result',t)
        self.assertEqual('ok',read['output'])
        self.assertEqual('open_this_answer_before_accepting',self.launch('verify',t,'--accept',rc=2)['blocked'])
        self.assertEqual('COMPLETED',self.launch('verify',t,'--accept','--opened',read['artifact_sha256'][:12])['status'])
        self.assertEqual('ok',self.launch('doctor')['integrity'])
