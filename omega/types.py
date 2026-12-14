from datetime import datetime, timezone
from uuid import uuid4
import json

def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def uid():
    return str(uuid4())

def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',',':'))

CLOUD = ('claude','codex','agy')
LOCAL = ('llamacpp','ollama')
TERMINAL = {'COMPLETED','CANCELLED','FAILED'}
ACTIVE = {'RUNNING','CANCEL_REQUESTED'}
IDLE = {'QUEUED','WAITING_RESOURCE','WAITING_APPROVAL','RETRY_WAIT','PAUSED'}
class Blocked(Exception):
    """A safe, bounded reason code suitable for the journal."""
