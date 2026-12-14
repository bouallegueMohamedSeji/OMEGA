from tests import Case,patch
from omega import routing

class Routing(Case):
    def test_p07_missing_model(self):
        self.pretend_local_installed()
        t=self.create(mode='offline',tool=None)
        with patch('omega.discovery.weight',return_value=None):
            self.assertEqual('PAUSED',self.dispatch(t))
        self.assertEqual(0,self.sql('select count(*) from attempts'))
    def test_deterministic_first(self):
        self.assertEqual('deterministic',routing.choices(self.db,self.spec,self.cfg)[0]['adapter'])
    def test_no_public_approval(self):
        t=self.cloud('claude')
        with patch('omega.controller.win.managed') as mock,patch('omega.discovery.weight',return_value=None):
            self.dispatch(t)
            mock.assert_not_called()
