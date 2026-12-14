from tests import Case
from omega.types import Blocked

class Policy(Case):
    def test_p05_unverified_billing(self):
        with self.assertRaises(Blocked):self.create(tool=None,provider='claude',classification='public')
    def test_s02_mode(self):
        for mode in ['local','offline']:
            with self.assertRaises(Blocked):self.create(tool=None,mode=mode,classification='public',included=['agy'])
    def test_s03_no_expansion(self):
        from omega.cli import parser,execute
        t=self.cloud('claude')
        with self.assertRaises(Blocked):
            execute(parser(self.cfg).parse_args(['resume',t,'--included','agy']),self.root,self.cfg,self.db)
    def test_s05_unverified_isolation(self):
        with self.assertRaises(Blocked):self.create(tool=None,classification='private')
    def test_s06_protected(self):
        with self.assertRaises(Blocked):self.create(classification='protected')
    def test_modes(self):
        for mode in self.cfg['modes']:
            with self.assertRaises(Blocked):self.create(mode=mode,classification='protected')
