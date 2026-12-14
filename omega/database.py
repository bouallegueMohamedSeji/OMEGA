import sqlite3,hashlib
from contextlib import contextmanager
from omega.types import now
from omega.config import ROOT

@contextmanager
def tx(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise

def connect(root=ROOT):
    f=root/'state'/'omega.db'
    db=sqlite3.connect(f,timeout=5,isolation_level=None)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    if db.execute('PRAGMA journal_mode=WAL').fetchone()[0]!='wal':
        raise ValueError('local WAL unavailable')
    db.execute('PRAGMA synchronous=FULL')
    try:migrate(db,root/'migrations' if (root/'migrations').is_dir() else ROOT/'migrations')
    except BaseException:
        db.close()
        raise
    return db

def digests(sql):
    """Raw digest (the stored v1 form) and a whitespace-insensitive digest."""
    return {hashlib.sha256(sql).hexdigest(),hashlib.sha256(b' '.join(sql.split())).hexdigest()}

def statements(sql):
    """Split a script into complete statements (trigger bodies included); drop its own BEGIN/COMMIT."""
    buf=''
    for part in sql.split(';'):
        buf+=part+';'
        if sqlite3.complete_statement(buf):
            word=' '.join(buf.split()).rstrip(';').upper()
            if word and word not in ('BEGIN','BEGIN IMMEDIATE','BEGIN TRANSACTION','COMMIT','END'):yield buf
            buf=''

def applied(db,version):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='schema_versions'").fetchone():return None
    return db.execute('SELECT checksum FROM schema_versions WHERE version=?',(version,)).fetchone()

def migrate(db,folder):
    files=sorted((int(f.name.split('_')[0]),f) for f in folder.glob('[0-9][0-9][0-9]_*.sql'))
    if [v for v,_ in files]!=list(range(1,len(files)+1)):raise ValueError('migration numbering gap')
    for version,f in files:
        sql=f.read_bytes()
        row=applied(db,version)
        if not row:
            # Body and version row commit together, and the check repeats under the write lock,
            # so a crash or a concurrent first run can never apply a migration twice.
            with tx(db):
                row=applied(db,version)
                if not row:
                    for statement in statements(sql.decode()):db.execute(statement)
                    db.execute('INSERT INTO schema_versions VALUES(?,?,?)',(version,now(),hashlib.sha256(b' '.join(sql.split())).hexdigest()))
                    continue
        if row[0] not in digests(sql):raise ValueError('schema version mismatch')
    if db.execute('SELECT max(version) FROM schema_versions').fetchone()[0]!=len(files):
        raise ValueError('database is newer than this code')

def rows(db,sql,*params):
    return [dict(x) for x in db.execute(sql,params)]
