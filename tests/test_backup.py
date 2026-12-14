from tests import Case
from omega import backup,checkpoints
from pathlib import Path
import sqlite3
class Backup(Case):
    def test_s07_snapshot(self):
        key=self.create()
        self.dispatch(key)
        path=Path(backup.backup(self.db,self.root)['backup'])
        s=sqlite3.connect(path/'omega.db')
        try:
            self.assertEqual('ok',s.execute('pragma integrity_check').fetchone()[0])
            self.assertEqual('alpha beta',checkpoints.read(path,*s.execute('select objective_ref,objective_hash from tasks').fetchone()))
        finally:s.close()
