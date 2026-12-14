from tests import Case,patch
from omega import tasks,verification,checkpoints
from omega.types import Blocked
from tests.fixtures.mock_provider import success
class Tasks(Case):
    def test_cancel_queued(self):
        t=self.create()
        tasks.cancel(self.db,t)
        with self.assertRaises(Blocked):self.dispatch(t)
        self.assertEqual('CANCELLED',tasks.get(self.db,t)['status'])
    def test_bad_json(self):
        self.assertEqual('FAILED',self.dispatch(self.create(tool='json')))
    def test_pure(self):
        t=self.create()
        self.assertEqual('COMPLETED',self.dispatch(t))
        cp=tasks.latest(self.db,t)
        self.assertIn('"words":2',checkpoints.read(self.root,cp['state_ref'],cp['artifact_hash']))
        with self.assertRaises(Blocked):self.dispatch(t)
    def test_requires_review(self):
        t=self.cloud('claude')
        with patch('omega.controller.win.managed',side_effect=success):
            self.assertEqual('VERIFYING',self.dispatch(t,['claude']))
        self.assertEqual('accepted',verification.verify(self.db,self.root,t,True))
        self.assertEqual('COMPLETED',tasks.get(self.db,t)['status'])
    def test_tamper(self):
        t=self.create()
        r=tasks.get(self.db,t)
        (self.root/'artifacts'/r['objective_ref']).write_bytes(b'bad')
        with self.assertRaises(ValueError):self.dispatch(t)
    def test_bounds(self):
        with self.assertRaises(Blocked):self.create('A'*24001)
