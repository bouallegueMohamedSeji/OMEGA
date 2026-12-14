import hashlib,shutil,sqlite3
from tests import Case
from omega import config,database

class Migrations(Case):
    def own_root(self):
        shutil.copytree(config.ROOT/'migrations',self.root/'migrations')
        self.next=len(list((self.root/'migrations').glob('[0-9][0-9][0-9]_*.sql')))+1
        self.db.close()
        return self.root/'migrations'

    def test_existing_raw_checksum_db_opens(self):
        folder=self.own_root()
        raw=hashlib.sha256((folder/'001_foundation.sql').read_bytes()).hexdigest()
        db=sqlite3.connect(self.root/'state'/'omega.db')
        with db:db.execute('UPDATE schema_versions SET checksum=? WHERE version=1',(raw,))
        db.close()
        database.connect(self.root).close()

    def test_whitespace_edit_opens(self):
        f=self.own_root()/'001_foundation.sql'
        f.write_bytes(f.read_bytes().replace(b'\n',b'\n\n'))
        database.connect(self.root).close()

    def test_new_migration_applied_once(self):
        folder=self.own_root()
        (folder/f'{self.next:03d}_test.sql').write_text('BEGIN IMMEDIATE;CREATE TABLE t(x);COMMIT;')
        for _ in range(2):
            db=database.connect(self.root)
            self.assertEqual(list(range(1,self.next+1)),[r[0] for r in db.execute('SELECT version FROM schema_versions ORDER BY 1')])
            db.close()

    def test_real_edit_rejected(self):
        f=self.own_root()/'001_foundation.sql'
        f.write_bytes(f.read_bytes().replace(b'reason TEXT);',b'reason TEXT, extra TEXT);',1))
        with self.assertRaisesRegex(ValueError,'mismatch'):database.connect(self.root)

    def test_failed_migration_rolls_back_completely(self):
        folder=self.own_root()
        bad=folder/f'{self.next:03d}_alter.sql'
        bad.write_text('BEGIN IMMEDIATE;\nALTER TABLE tasks ADD COLUMN z TEXT;\nINSERT INTO missing_table VALUES(1);\nCOMMIT;\n')
        with self.assertRaises(sqlite3.OperationalError):database.connect(self.root)
        bad.write_text('BEGIN IMMEDIATE;\nALTER TABLE tasks ADD COLUMN z TEXT;\nCOMMIT;\n')
        db=database.connect(self.root)  # would fail with "duplicate column" if the first try half-applied
        self.assertIn('z',[r[1] for r in db.execute('PRAGMA table_info(tasks)')])
        db.close()

    def test_trigger_bodies_survive_splitting(self):
        sql='BEGIN;CREATE TABLE a(x);CREATE TRIGGER t AFTER INSERT ON a BEGIN SELECT 1; SELECT 2; END;COMMIT;'
        self.assertEqual(2,len(list(database.statements(sql))))
