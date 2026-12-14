import sqlite3
from tests import Case
from omega import database,tasks,controller
from omega.types import Blocked

class DB(Case):
    def test_c04_single_atomic_claim(self):
        t=self.create()
        controller.claim(self.db,t,'deterministic',self.spec)
        other=database.connect(self.root)
        try:
            with self.assertRaises(Blocked):controller.claim(other,t,'deterministic',self.spec)
        finally:other.close()
        self.assertEqual(1,self.sql('select count(*) from attempts'))
    def test_c06_unique_intent(self):
        t=self.create()
        controller.claim(self.db,t,'deterministic',self.spec)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO effects SELECT 'other',NULL,idempotency_key,'pure','intent',NULL FROM effects")
    def test_c07_reopen(self):
        key=self.create()
        self.db.close()
        self.db=database.connect(self.root)
        self.addCleanup(self.db.close)
        self.assertEqual('QUEUED',tasks.get(self.db,key)['status'])
    def test_foreign_keys_wal(self):
        self.assertEqual('wal',self.sql('pragma journal_mode'))
        self.assertEqual(1,self.sql('pragma foreign_keys'))
