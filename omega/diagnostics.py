from omega.database import rows
from omega import resources,discovery
from omega.types import CLOUD,LOCAL
from omega.health import blocked
from omega.adapters.hermes import interface
import sys,sqlite3

def auth_hint(name):
    path={'claude':'.claude/.credentials.json','codex':'.codex/auth.json'}.get(name)
    if not path:return 'unknown'
    return 'artifact_present_unverified' if (discovery.HOME/path).is_file() else 'unknown'

def providers(db,cfg):
    return [{'adapter':n,'pool':cfg['providers'][n]['pool'],'installed':bool(discovery.executable(n)),
         'block':blocked(db,cfg,n),'last_observation':rows(db,'SELECT state,observed_at,retry_after FROM provider_health WHERE provider_id=?',n),
         'quota':'unknown' if n in CLOUD else 'n/a','authentication':auth_hint(n) if n in CLOUD else 'n/a'} for n in CLOUD+LOCAL]

def status(db,cfg):
    return {'core':'4.1.0','owner':'foreground','tasks':dict(db.execute('SELECT status,count(*) FROM tasks GROUP BY status')),
      'registry':dict(db.execute('SELECT type,count(*) FROM capabilities GROUP BY type')),
      'resources_mib':resources.telemetry(),
      'active':rows(db,"SELECT resource,task_id,owner_pid FROM resource_leases WHERE status='held'"),
      'providers':providers(db,cfg),
      'recent':rows(db,'SELECT task_id,adapter_id,status,reason,ended_at FROM attempts ORDER BY rowid DESC LIMIT 5'),
      'measurements':rows(db,'SELECT capability_id,count(*) attempts,sum(success) accepted,round(avg(duration_ms)) avg_ms FROM measurements GROUP BY capability_id')}

def doctor(db,cfg):
    return {'python':sys.version.split()[0],'sqlite':sqlite3.sqlite_version,'integrity':db.execute('PRAGMA integrity_check').fetchone()[0],
     'foreign_key_violations':len(db.execute('PRAGMA foreign_key_check').fetchall()),
     'journal':db.execute('PRAGMA journal_mode').fetchone()[0],
     'mismatched_tasks':len(rows(db,'SELECT t.id FROM tasks t WHERE revision!=(SELECT COUNT(*) FROM events e WHERE t.id=e.task_id)')),
     'runtime':{n:bool(discovery.executable(n)) for n in CLOUD+LOCAL+('hermes','nvidia-smi')},
     'weights':{n:bool(discovery.weight(cfg['resources'],n)) for n in cfg['resources']['models']},
     'interface':interface(),'warnings':['No background dispatcher','External watchdogs do not honor Omega locks',
     'Cloud billing must be confirmed per launch','Private model isolation is unverified']}
