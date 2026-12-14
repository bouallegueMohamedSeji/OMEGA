from tests import Case,patch
from tests.test_scheduler import D
from omega import routing
from omega.types import Blocked
class Offline(Case):
    def test_c01_no_hermes(self):
        with patch('omega.discovery.executable',return_value=None):
            self.assertEqual('COMPLETED',self.dispatch(self.create()))
    def test_c02_no_network(self):
        with patch('socket.socket.connect',side_effect=AssertionError):
            self.assertEqual('COMPLETED',self.dispatch(self.create(mode='offline')))
    def test_c03_no_gpu(self):
        self.pretend_local_installed()
        t=self.create(tool=None,mode='offline')
        with patch('omega.resources.telemetry',return_value={}):
            self.assertEqual('WAITING_RESOURCE',self.dispatch(t))
    def test_p06_local_fallback(self):
        self.pretend_local_installed()
        t=self.create(tool=None)
        with patch('omega.resources.telemetry',return_value=D),patch('omega.controller.win.managed',return_value=(0,'OMEGA_FINAL: ready','',None)) as call:
            self.assertEqual('VERIFYING',self.dispatch(t))
            self.assertIn('--offline',call.call_args.args[0])
