from tests import Case,patch,json,Path
from omega import resources,controller,scheduler
from omega.types import Blocked
D=json.loads((Path(__file__).parent/'fixtures/mock_resources.json').read_text())

class Scheduling(Case):
    def test_g01_resident(self):
        self.assertEqual('existing_residency',resources.admission(dict(D,resident=1),self.cfg['resources'],'gemma'))
    def test_g02_mid_render(self):
        key=self.create()
        m=scheduler.Monitor(self.db,key,self.cfg['resources'],'gemma','llamacpp')
        with patch('omega.scheduler.telemetry',side_effect=[D,dict(D,render=True)]),patch('omega.scheduler.time.monotonic',side_effect=[1,1,5,5]):
            self.assertIsNone(m())
            self.assertEqual('external_renderer',m())
    def test_g03_low_ram(self):
        self.assertEqual('ram_headroom',resources.admission(dict(D,ram=4000),self.cfg['resources'],'qwen4'))
    def test_g04_no_telemetry(self):
        self.assertEqual('telemetry_missing',resources.admission(dict(D,util=None),self.cfg['resources'],'gemma'))
    def test_g05_conflict(self):
        t1,t2=self.create(),self.create()
        controller.claim(self.db,t1,'llamacpp',self.spec)
        with self.assertRaises(Blocked):controller.claim(self.db,t2,'llamacpp',self.spec)
    def test_g06_no_external_eviction(self):
        self.pretend_local_installed()
        t=self.create(mode='offline',tool=None)
        with patch('omega.resources.telemetry',return_value=dict(D,resident=1)),patch('omega.controller.win.managed') as proc:
            self.assertEqual('WAITING_RESOURCE',self.dispatch(t))
            proc.assert_not_called()
    def test_commit(self):
        self.assertEqual('commit_headroom',resources.admission(dict(D,commit=8000),self.cfg['resources'],'gemma'))

class Coexistence(Case):
    def test_small_resident_coexists(self):
        small={'name':'qwen3guard','size_vram':900*2**20}
        big={'name':'other','size_vram':14*2**30}
        self.assertEqual([big],resources.blocking([small,big]))
    def test_local_budget_per_model(self):
        conf=self.cfg['resources']
        self.assertGreater(resources.local_cap(conf,'gemma'),24000)  # 16K context: any accepted input fits
        self.assertEqual((conf['context']-2306)*3,resources.local_cap(conf,'qwen3'))
    def test_ollama_unloads_after_answer(self):
        from omega.adapters import ollama
        import json
        body=json.loads(ollama.command('x',self.cfg['resources'],'hi','high','gemma')[1])
        self.assertEqual(0,body['keep_alive'])
        self.assertEqual(16384,body['options']['num_ctx'])
