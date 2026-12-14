from tests import Case,patch
from omega.types import Blocked
class Privacy(Case):
    def test_s01_local_only(self):
        marker='canary_z721_private_content'
        t=self.create(marker,classification='private')
        with patch('socket.socket.connect',side_effect=AssertionError),patch('omega.controller.win.managed',side_effect=AssertionError):
            self.assertEqual('COMPLETED',self.dispatch(t))
        self.assertNotIn(marker,' '.join(self.db.iterdump()))
        for path in (self.root/'artifacts').iterdir():self.assertNotIn(marker.encode(),path.read_bytes())
    def test_s04_credential_redaction(self):
        with self.assertRaises(Blocked):self.create('password=synthetic123')
        self.assertNotIn('synthetic123',' '.join(self.db.iterdump()))
