from tests import Case
from omega.adapters import base
from omega import discovery
class Adapters(Case):
    def test_partial_codex_stream_not_replayed(self):
        out='{"type":"turn.started"}\\n{"type":"item.started"}'
        self.assertEqual('UNKNOWN',base.normalize('codex',1,out,'usage limit',None)[1])
    def test_parsers(self):
        for name,out in [('codex','{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}\n{"type":"turn.completed"}'),
                         ('claude','{"result":"ok"}'),('agy','{"status":"SUCCESS","response":"ok"}'),
                         ('llamacpp','[End thinking] OMEGA_FINAL: ok'),('ollama','{"message":{"content":"ok"},"done":true}')]:
            self.assertEqual('ok',base.normalize(name,0,out,'',None)[0])
    def test_missing_final(self):
        self.assertIsNone(base.normalize('codex',0,'{"type":"turn.started"}','',None)[0])
    def test_sensitive(self):
        # Kept for review rather than discarded; the controller flags it (tests/test_recovery.py).
        self.assertEqual(('password=synthetic',None,None),base.normalize('claude',0,'{"result":"password=synthetic"}','',None))
    def test_cloud_commands(self):
        for n,flag in [('agy','--sandbox'),('codex','read-only'),('claude','--safe-mode')]:
            with self.subTest(n):
                if not discovery.executable(n):
                    self.skipTest(n+' CLI is not installed here')
                args,stdin=base.build(n,self.spec,self.cfg,'synthetic')
                self.assertIn(flag,args)
                self.assertTrue(all('bypass' not in x for x in args))
