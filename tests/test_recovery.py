from tests import Case,patch,sys,os
from omega import tasks,controller,windows_jobs,recovery
from omega.types import Blocked
from tests.fixtures.mock_provider import ambiguous,success,hard_limit

class Recovery(Case):
    def test_r02_live_process(self):
        t=self.create()
        aid=controller.claim(self.db,t,'claude',self.spec)
        self.db.execute('update attempts set process_id=?,process_created_at=? where id=?',(os.getpid(),windows_jobs.process_stamp(os.getpid()),aid))
        self.assertEqual('worker_may_be_alive',recovery.reconcile(self.db,t)[0]['reason'])
        with self.assertRaises(Blocked):self.dispatch(t)
    def test_r03_opaque_intent(self):
        t=self.cloud('claude','agy')
        with patch('omega.controller.win.managed',side_effect=ambiguous) as worker:
            self.assertEqual('RECOVERY_REQUIRED',self.dispatch(t,['claude','agy']))
            with self.assertRaises(Blocked):self.dispatch(t,['claude','agy'])
            self.assertEqual(1,worker.call_count)
        self.assertEqual('CANCELLED',recovery.reconcile(self.db,t,'abandon')[0]['status'])
    def test_r04_cancel_while_active(self):
        t=self.cloud('claude')
        def cancel(*args):
            tasks.cancel(self.db,t)
            return 1,'','','cancelled'
        with patch('omega.controller.win.managed',side_effect=cancel):
            self.assertEqual('RECOVERY_REQUIRED',self.dispatch(t,['claude']))
        self.assertEqual('CANCELLED',recovery.reconcile(self.db,t,'safe')[0]['status'])
    def test_r06_handoff(self):
        t=self.cloud('claude','agy')
        with patch('omega.controller.win.managed',side_effect=[hard_limit(),success()]) as worker:
            self.dispatch(t,['claude','agy'])
            self.assertIn('alpha beta',worker.call_args_list[0].args[1])
            self.assertIn('alpha beta',worker.call_args_list[1].args[0][-1])
            self.assertNotIn('--resume',worker.call_args_list[1].args[0])
    def test_verifying_crash_reconciled(self):
        t=self.create()
        with patch('omega.controller.verification.verify'):  # controller dies before checking
            self.assertEqual('VERIFYING',self.dispatch(t))
        self.assertEqual('COMPLETED',recovery.reconcile(self.db,root=self.root)[0]['status'])
    def test_bad_artifact_does_not_block_recovery(self):
        t=self.create()
        with patch('omega.controller.verification.verify'):
            self.dispatch(t)
        cp=tasks.latest(self.db,t)
        (self.root/'artifacts'/cp['state_ref']).write_bytes(b'tampered')
        report=recovery.reconcile(self.db,root=self.root)
        self.assertEqual('ValueError',report[0]['error'])
        self.assertEqual('COMPLETED',self.dispatch(self.create()))  # other work still runs
    def test_cancel_before_verify_no_raise(self):
        t=self.create()
        real=controller.verification.verify
        def late_cancel(db,root,key):
            tasks.cancel(db,key)
            return real(db,root,key)
        with patch('omega.controller.verification.verify',side_effect=late_cancel):
            self.assertEqual('CANCELLED',self.dispatch(t))
    def test_cloud_model_recorded_and_secret_flagged(self):
        t=self.cloud('claude')
        out='{"result":"Use password=hunter22hunter to log in","is_error":false}'
        with patch('omega.controller.base.build',return_value=(['x'],'')),patch('omega.controller.win.managed',return_value=(0,out,'',None)):
            self.assertEqual('VERIFYING',self.dispatch(t,['claude']))
        self.assertEqual(self.cfg['providers']['claude']['model'],self.sql('select model from attempts'))
        self.assertEqual(1,self.sql("select count(*) from events where event_type='output.flagged_sensitive'"))
    def test_stale_pure_attempt(self):
        t=self.create()
        controller.claim(self.db,t,'deterministic',self.spec)
        self.assertEqual('PAUSED',recovery.reconcile(self.db,t)[0]['status'])
        self.assertEqual('COMPLETED',self.dispatch(t))
