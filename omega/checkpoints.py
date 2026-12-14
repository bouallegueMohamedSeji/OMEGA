import hashlib
from pathlib import Path
from omega.redaction import transform
from omega.types import uid

def save(root,content):
    body=transform(content.encode('utf-8'))
    key=uid()+'.bin'
    p=root/'artifacts'/key
    with p.open('xb') as f:
        import os
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    return key,hashlib.sha256(body).hexdigest()

def read(root,ref,digest):
    if not ref or Path(ref).name!=ref or ':' in ref:
        raise ValueError('invalid artifact')
    data=(root/'artifacts'/ref).read_bytes()
    if hashlib.sha256(data).hexdigest()!=digest:
        raise ValueError('artifact failed verification')
    return transform(data,True).decode('utf-8')
