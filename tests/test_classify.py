import time
from tests import Case,patch
from omega.adapters import base
from omega import health

class Classify(Case):
    def test_model_prose_on_failure_is_not_a_provider_error(self):
        # Non-zero exit with model-like stdout: only stderr and structured error fields count.
        for out in ('To handle a timeout, retry with billing 429 backoff.','{"type":"item.completed","text":"429"}'):
            self.assertEqual('UNKNOWN',base.normalize('claude',1,out,'',None)[1],out)
    def test_status_codes_need_boundaries(self):
        self.assertEqual('UNKNOWN',health.classify('request id 7429'))
        self.assertEqual('NETWORK_UNAVAILABLE',health.classify('HTTP 503 request id 4290a'))
        self.assertEqual('RATE_LIMITED',health.classify('error 429 too many'))
    def test_structured_errors_still_classified(self):
        out='{"type":"result","is_error":true,"result":"API Error: 429 rate limit"}'
        self.assertEqual('RATE_LIMITED',base.normalize('claude',1,out,'',None)[1])
        self.assertEqual('QUOTA_EXHAUSTED',base.normalize('codex',1,'{"type":"error","message":"usage limit reached"}','',None)[1])
    def test_codex_error_after_turn_started(self):
        out='{"type":"turn.started"}\n{"type":"error","message":"usage limit reached"}'
        self.assertEqual('QUOTA_EXHAUSTED',base.normalize('codex',1,out,'',None)[1])
    def test_retry_after_capped(self):
        self.assertEqual(3600,base.normalize('claude',1,'','429 Retry-After: 99999999',None)[2])
    def test_ollama_refusal_is_a_resource_wait(self):
        self.assertEqual('existing_residency',base.normalize('ollama',75,'','',None)[1])
    def test_rejections_expire(self):
        t=self.cloud('agy')
        envelope='{"status":"ERROR","result":"billing required"}'
        with patch('omega.controller.base.build',return_value=(['x'],'')),patch('omega.controller.win.managed',return_value=(1,envelope,'',None)):
            self.dispatch(t,['agy'])
        self.assertEqual('BILLING_REQUIRED',health.blocked(self.db,self.cfg,'agy'))
        until=self.sql("select retry_after from provider_health where provider_id='agy'")
        self.assertLessEqual(until,time.time()+3601)
        with patch('omega.health.time.time',return_value=until+1):
            self.assertIsNone(health.blocked(self.db,self.cfg,'agy'))
