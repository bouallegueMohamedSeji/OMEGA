from tests import Case,patch
from omega import health,database
from tests.fixtures.mock_provider import hard_limit,success

class Health(Case):
    def test_bounded_transient_retries(self):
        t=self.create(tool=None,classification='public',provider='claude',included=['claude'])
        with patch('omega.controller.win.managed',return_value=(1,'','429',None)) as worker:
            self.assertEqual('FAILED',self.dispatch(t,['claude']))
            self.assertEqual(3,worker.call_count)
    def test_p01_provider_failover(self):
        t=self.cloud('claude','agy')
        with patch('omega.controller.win.managed',side_effect=[hard_limit(),success()]):
            self.assertEqual('VERIFYING',self.dispatch(t,['claude','agy']))
        self.assertEqual(['claude','agy'],[r[0] for r in self.db.execute('select adapter_id from attempts order by rowid')])
        self.assertEqual('QUOTA_EXHAUSTED',health.blocked(self.db,self.cfg,'claude'))
    def test_p02_backoff(self):
        t=self.create(tool=None,classification='public',provider='claude',included=['claude'])
        with patch('omega.controller.win.managed',return_value=(1,'','429 Retry-After: 60',None)) as worker:
            self.assertEqual('RETRY_WAIT',self.dispatch(t,['claude']))
            self.assertEqual('RETRY_WAIT',self.dispatch(t,['claude']))
            self.assertEqual(1,worker.call_count)
    def test_p03_auth(self):
        self.assertEqual('AUTH_REQUIRED',health.classify('401 unauthorized'))
        with database.tx(self.db):health.update(self.db,self.cfg,'agy','AUTH_REQUIRED')
        self.assertEqual('AUTH_REQUIRED',health.blocked(self.db,self.cfg,'agy'))
    def test_p04_pool(self):
        with database.tx(self.db):health.update(self.db,self.cfg,'codex','QUOTA_EXHAUSTED')
        self.assertEqual('QUOTA_EXHAUSTED',health.blocked(self.db,self.cfg,'hermes'))
        self.assertIsNone(health.blocked(self.db,self.cfg,'agy'))
    def test_quota_vs_throttle(self):
        self.assertEqual('QUOTA_EXHAUSTED',health.classify('429 weekly limit'))
        self.assertEqual('RATE_LIMITED',health.classify('429'))
