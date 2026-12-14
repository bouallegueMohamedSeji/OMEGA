"""Exercise actual Tk widgets on a hidden window with disposable journals."""
import json
import threading
import time
from pathlib import Path
from tests import Case, patch
from tests.test_scheduler import D
from omega import desk, review, tasks
from omega.adapters import base
from omega.types import Blocked
from omega.vessel import Session


class ReviewCase(Case):
    def setUp(self):
        super().setUp()
        self.telemetry=self.enterContext(patch('omega.resources.telemetry',return_value=D))
        self.enterContext(patch('omega.discovery.executable',return_value='C:/example.exe'))
        self.enterContext(patch('omega.adapters.base.executable',return_value='C:/example.exe'))
        self.enterContext(patch('omega.discovery.weight',return_value=Path('model.gguf')))
        self.enterContext(patch('omega.adapters.llamacpp.weight',return_value=Path('model.gguf')))
        self.worker=self.enterContext(patch('omega.controller.win.managed',
                        return_value=(0,'OMEGA_FINAL: a sample','',None)))

    def proof(self,key):
        return review.proof(self.db,key)


class Evidence(ReviewCase):
    def test_metadata_only_and_read_only(self):
        key=self.create('no-private-payload')
        self.dispatch(key)
        before=self.db.total_changes
        with patch('omega.checkpoints.read',side_effect=AssertionError):
            r=self.proof(key)
            self.assertEqual('recomputed',r['verdict'])
            self.assertNotIn('no-private-payload',json.dumps([review.board(self.db),r]))
            self.assertEqual(64,len(r['artifact_sha256']))
        self.assertEqual(before,self.db.total_changes)

    def test_tampered_artifact(self):
        key=self.create()
        self.dispatch(key)
        cp=tasks.latest(self.db,key)
        (self.root/'artifacts'/cp['state_ref']).write_bytes(b'bad fixture')
        with self.assertRaisesRegex(Blocked,'checkpoint_could_not'):
            review.open_checked(self.db,self.root,key)

    def test_checker_can_disagree(self):
        key=self.create()
        self.dispatch(key)
        with patch('omega.adapters.deterministic.execute',return_value={'wrong':True}):
            with self.assertRaisesRegex(Blocked,'failed_check'):
                review.open_checked(self.db,self.root,key)

    def test_acceptance_requires_exact_opened_result(self):
        key=self.create(tool=None,provider='llamacpp')
        self.dispatch(key)
        r=self.proof(key)
        self.assertEqual('structure_only',r['verdict'])
        output,digest=review.open_checked(self.db,self.root,key)
        self.assertEqual('a sample',output)
        for other in (None,(key,'stale'),('other',digest)):
            with self.assertRaises(Blocked):
                review.accept_opened(self.db,self.root,key,other)
        review.accept_opened(self.db,self.root,key,(key,digest))
        self.assertEqual('accepted_by_user',self.proof(key)['verdict'])

    def test_inbox_order_and_hold(self):
        done=self.create()
        self.dispatch(done)
        self.create()
        key=self.create(tool=None,provider='llamacpp')
        self.dispatch(key)
        self.assertEqual(['VERIFYING','QUEUED','COMPLETED'],[x['status'] for x in review.board(self.db)])
        self.assertFalse(self.proof(self.cloud('agy'))['local_resume'])

    def test_policy_no_send(self):
        for p in ('claude','agy','codex'):
            d=review.Draft(p,'balanced','example')
            self.assertIsNone(d.preflight(self.root,self.cfg,self.db))
            with self.assertRaises(Blocked):
                d.queue(self.root,self.cfg,self.db)
            for mode in ('local','offline'):
                with self.assertRaises(Blocked):
                    review.Draft(p,mode,'sample').options(self.cfg,True)
            with self.assertRaises(Blocked):
                review.Draft(p,'deep','password=synthetic').preflight(self.root,self.cfg,self.db)
        self.worker.assert_not_called()
        self.assertFalse(review.board(self.db))

    def test_payload_and_model_match(self):
        for mode in self.cfg['modes']:
            if mode in ('offline','local'):
                continue
            for p in ('claude','codex','agy'):
                d=review.Draft(p,mode,'unit-example')
                args,body=base.build(p,d.options(self.cfg,True),self.cfg,d.text)
                self.assertIn(args[args.index('--model')+1],d.destination(self.cfg))
                self.assertEqual(body or args[-1],base.compose(p,'text',d.text))

    def test_vessel_aliases_and_proof(self):
        ui=Session(self.root,self.cfg,self.db)
        self.assertEqual(ui.handle('/model'),ui.handle('/models'))
        self.assertLess(len(ui.handle('/help').splitlines()),10)
        self.assertIn('/proof',ui.handle('/help all'))
        ui.handle('/model agy')
        self.assertTrue(ui.route.endswith('-high'))
        self.assertTrue(all(len(x)<=40 for x in ui.home(40).splitlines()))
        ui.handle('/stats sample')
        self.assertIn('matched',ui.handle('/proof'))
        self.assertIn('COMPLETED',ui.handle('/inbox'))
        self.assertNotIn('payload_json',ui.handle('/inspect'))


class Interface(ReviewCase):
    def setUp(self):
        super().setUp()
        self.errors=[]
        self.w=desk.tk.Tk()
        self.w.withdraw()
        self.w.report_callback_exception=lambda typ,val,trace:self.errors.append(val)
        self.addCleanup(self.cleanup_ui)
        self.app=desk.Desk(self.w,self.root,self.cfg,self.db)
        self.wait()
        self.ask=self.enterContext(patch.object(self.app,'ask',return_value=True))

    def cleanup_ui(self):
        if self.app.busy:
            self.app.stop()
            self.app.worker.join(4)
        try:
            self.w.after_cancel(self.app.poll_id)
            self.w.destroy()
        except desk.tk.TclError:
            pass
        self.assertFalse(self.errors)

    def wait(self):
        until=time.monotonic()+6
        while self.app.busy and time.monotonic()<until:
            self.w.update()
            time.sleep(.01)
        self.w.update()
        self.assertFalse(self.app.busy)
        self.assertFalse(self.errors)

    def plan(self,route='gemma'):
        a=self.app
        a.destination.set(next(n for n,k in a.routes.items() if k==route))
        desk.replace(a.input,'example',False)
        self.w.update()
        a.runbtn.invoke()
        self.wait()
        self.assertIsNotNone(a.plan)

    def test_first_run_clicks(self):
        a=self.app
        a.samplebtn.invoke()
        self.w.update()
        self.assertEqual('Built-in tool',a.destination.get())
        self.assertEqual('offline',a.mode.get())
        a.runbtn.invoke()
        self.wait()
        self.assertFalse(review.board(self.db))
        a.runbtn.invoke()
        self.wait()
        self.assertIn('9 words',a.output.get('1.0','end'))
        self.assertEqual('recomputed',self.proof(a.key)['verdict'])
        self.assertEqual('disabled',a.acceptbtn.cget('state'))
        self.worker.assert_not_called()

    def test_busy_local_queue(self):
        self.telemetry.return_value=dict(D,resident=1)
        self.plan()
        a=self.app
        self.assertEqual('existing_residency',a.block)
        a.run()
        self.assertFalse(review.board(self.db))
        a.preview()
        self.wait()
        a.savebtn.invoke()
        self.assertEqual('QUEUED',self.proof(a.key)['status'])
        self.worker.assert_not_called()
        self.telemetry.return_value=D
        a.resumebtn.invoke()
        self.wait()
        self.assertEqual('VERIFYING',self.proof(a.key)['status'])
        self.assertEqual(1,self.worker.call_count)

    def test_decline_means_no_transport(self):
        self.plan('claude')
        with patch('omega.desk.confirm_cloud',return_value=False):
            self.app.runbtn.invoke()
        self.worker.assert_not_called()
        self.assertFalse(review.board(self.db))

    def test_close_approval_dialog_declines(self):
        def close_dialog():
            for widget in self.w.winfo_children():
                if isinstance(widget,desk.tk.Toplevel):
                    widget.destroy()
        self.w.after(60,close_dialog)
        self.assertFalse(desk.confirm_cloud(self.w,review.Draft('agy','deep','test'),self.cfg))
        self.worker.assert_not_called()

    def test_edit_invalidates_plan(self):
        self.plan('codex')
        self.app.input.insert('end',' plus another paragraph')
        self.w.update()
        self.assertIsNone(self.app.plan)
        self.app.run()
        self.worker.assert_not_called()
        self.assertFalse(review.board(self.db))

    def test_user_verification(self):
        self.plan()
        a=self.app
        a.runbtn.invoke()
        self.wait()
        self.assertEqual('normal',a.acceptbtn.cget('state'))
        self.assertIn('a sample',a.output.get('1.0','end'))
        a.acceptbtn.invoke()
        self.assertEqual('accepted_by_user',self.proof(a.key)['verdict'])
        self.assertIn('person',a.info.cget('text'))
        self.assertEqual('disabled',a.acceptbtn.cget('state'))

    def test_stop_before_late_result(self):
        started=threading.Event()
        release=threading.Event()
        def worker(*args):
            started.set()
            release.wait(4)
            return 0,'OMEGA_FINAL: late text','',None
        self.worker.side_effect=worker
        self.plan()
        a=self.app
        a.runbtn.invoke()
        self.assertTrue(started.wait(4))
        a.stopbtn.invoke()
        release.set()
        self.wait()
        self.assertFalse(a.worker.is_alive())
        self.assertEqual('CANCELLED',self.proof(a.key)['status'])
        self.assertNotIn('late text',a.output.get('1.0','end'))
        self.assertEqual(1,self.worker.call_count)

    def test_external_uncertainty_locks_resume(self):
        self.worker.side_effect=KeyboardInterrupt
        self.plan('agy')
        with patch('omega.desk.confirm_cloud',return_value=True):
            self.app.runbtn.invoke()
            self.wait()
        self.assertEqual('RECOVERY_REQUIRED',self.proof(self.app.key)['status'])
        self.app.resume()
        self.assertEqual(1,self.worker.call_count)

    def test_selection_never_opens_result(self):
        a=self.app
        key=self.create('synthetic data')
        self.dispatch(key)
        before=self.db.total_changes
        with patch('omega.checkpoints.read',side_effect=AssertionError):
            a.reload()
            a.tree.selection_set(key)
            self.w.update()
            self.assertEqual(key,a.key)
            self.assertIsNone(a.opened)
        self.assertEqual(before,self.db.total_changes)

    def test_cloud_consent_expires_after_one_request(self):
        a=self.app
        self.worker.return_value=(0,'{"result":"example answer"}','',None)
        self.plan('claude')
        with patch('omega.desk.confirm_cloud',side_effect=[True,False]) as confirm:
            a.runbtn.invoke()
            self.wait()
            self.assertEqual('VERIFYING',self.proof(a.key)['status'])
            a.preview()
            self.wait()
            a.runbtn.invoke()
        self.assertEqual(2,confirm.call_count)
        self.assertEqual(1,self.worker.call_count)
        self.assertEqual(1,len(review.board(self.db)))

    def test_unreadable_saved_answer_disables_decision(self):
        a=self.app
        self.plan()
        a.runbtn.invoke()
        self.wait()
        cp=tasks.latest(self.db,a.key)
        (self.root/'artifacts'/cp['state_ref']).write_bytes(b'bad fixture')
        a.showbtn.invoke()
        self.assertEqual('Check failed',a.badge.cget('text'))
        self.assertEqual('disabled',a.acceptbtn.cget('state'))
        self.assertIsNone(a.opened)
        self.assertEqual('VERIFYING',self.proof(a.key)['status'])
