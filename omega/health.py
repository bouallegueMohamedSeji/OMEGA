import re,time
from omega.events import emit
from omega.types import now
from omega.database import tx

def classify(text):
    s=text.lower()
    for reason,pattern in [
      ('QUOTA_EXHAUSTED',r'quota.exhaust|usage.limit|insufficient_quota|weekly.limit|daily.limit|out of quota|exceeded your current quota'),
      ('BILLING_REQUIRED',r'billing|purchase credits|insufficient credits|payment required'),
      ('AUTH_REQUIRED',r'not logged in|unauthorized|authentication failed|invalid api key|(?<![\w-])401(?![\w-])|login required'),
      ('MODEL_UNAVAILABLE',r'model not found|model .*not available|unknown model|model_not_found'),
      ('RATE_LIMITED',r'(?<![\w-])429(?![\w-])|rate.limit|too many requests'),
      ('NETWORK_UNAVAILABLE',r'connection refused|network is unreachable|timed out|timeout|connection reset|service unavailable|(?<![\w-])503(?![\w-])')]:
        if re.search(pattern,s):return reason
    return 'UNKNOWN'

def update(db,cfg,provider,state,delay=None):
    pool=cfg['providers'][provider]['pool']
    until=time.time()+delay if delay else None
    db.execute('INSERT OR REPLACE INTO provider_health VALUES(?,?,?,?,?,?)',(provider,pool,state,state,until,now()))
    emit(db,None,'provider.'+state.lower(),provider=provider,pool=pool)

def blocked(db,cfg,provider):
    pool=cfg['providers'][provider]['pool']
    for p,state,until in db.execute('SELECT provider_id,state,retry_after FROM provider_health WHERE quota_pool_id=?',(pool,)):
        if p!=provider and state not in ('QUOTA_EXHAUSTED','BILLING_REQUIRED','RATE_LIMITED'):continue
        if until and until<=time.time():continue
        if state not in ('AVAILABLE','UNKNOWN'):return state
    return None
