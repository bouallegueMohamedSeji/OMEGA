"""Run the suite and append one evidence line to logs/test-runs.jsonl. Usage: python -B tests/run_and_log.py"""
import hashlib,json,sqlite3,sys,unittest
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def code_hash():
    h=hashlib.sha256()
    for f in sorted([*ROOT.glob('omega/**/*.py'),*ROOT.glob('tests/**/*.py'),*ROOT.glob('migrations/*.sql'),*ROOT.glob('config/*.toml')]):
        h.update(str(f.relative_to(ROOT)).encode()+b'\0'+f.read_bytes())
    return h.hexdigest()

if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.discover(str(ROOT/'tests'),top_level_dir=str(ROOT)))
    entry={'at':datetime.now(timezone.utc).isoformat(timespec='seconds'),'python':sys.version.split()[0],
           'sqlite':sqlite3.sqlite_version,'code_sha256':code_hash(),'ran':result.testsRun,
           'failures':len(result.failures),'errors':len(result.errors),
           'skipped':[f'{t.id()}: {why}' for t,why in result.skipped]}
    (ROOT/'logs').mkdir(exist_ok=True)
    with open(ROOT/'logs'/'test-runs.jsonl','a',encoding='utf-8') as f:f.write(json.dumps(entry)+'\n')
    sys.exit(0 if result.wasSuccessful() else 1)
