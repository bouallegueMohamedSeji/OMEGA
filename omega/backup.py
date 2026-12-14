import sqlite3,hashlib,json,shutil
from datetime import datetime, timezone
from omega.types import uid
from omega.database import tx
from omega.events import emit

def backup(db,root):
    name=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uid()[:8]
    dest=root/'backups'/name
    dest.mkdir()
    snap=sqlite3.connect(dest/'omega.db')
    try:
        db.backup(snap)
        if snap.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or snap.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('snapshot damaged')
        (dest/'artifacts').mkdir()
        for ref,digest in snap.execute('SELECT objective_ref,objective_hash FROM tasks UNION SELECT state_ref,artifact_hash FROM checkpoints'):
            if len(ref)!=40 or not ref.endswith('.bin') or any(x not in '0123456789abcdef-' for x in ref[:-4]):
                raise ValueError('unsafe reference')
            target=dest/'artifacts'/ref
            shutil.copyfile(root/'artifacts'/ref,target)
            if hashlib.sha256(target.read_bytes()).hexdigest()!=digest: raise ValueError('artifact damaged')
    finally:
        snap.close()
    shutil.copytree(root/'config',dest/'config')
    report={str(f.relative_to(dest)):hashlib.sha256(f.read_bytes()).hexdigest() for f in dest.rglob('*') if f.is_file()}
    (dest/'manifest.json').write_text(json.dumps(report,indent=2))
    with tx(db):emit(db,None,'backup.verified',backup=name)
    return {'backup':str(dest),'files':len(report),'integrity':'ok'}
