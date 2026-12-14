from omega.types import uid,now,encode

def emit(db,task,event,**payload):
    if not db.in_transaction:
        raise RuntimeError('event outside transaction')
    stamp=now()
    seq=None
    if task:
        seq=db.execute('UPDATE tasks SET revision=revision+1,updated_at=? WHERE id=? RETURNING revision',
                       (stamp,task)).fetchone()[0]
    db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?,1)',
               (uid(),task,seq,event,stamp,'core',encode(payload)))
    return seq
