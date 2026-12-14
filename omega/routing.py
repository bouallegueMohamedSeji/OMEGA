from omega.types import LOCAL
from omega import health,policy,discovery

def choices(db,s,cfg):
    if s['tool']:return [{'adapter':'deterministic','blocked':None}]
    order=cfg['modes'][s['mode']]['order'] if s['provider']=='auto' else [s['provider']]
    result=[]
    for name in dict.fromkeys(order):
        reason=policy.denied(s,name,cfg)
        if not reason:reason=health.blocked(db,cfg,name)
        if not reason and not discovery.executable(name):reason='not_installed'
        if not reason and name in LOCAL and not discovery.weight(cfg['resources'],s['model']):
            reason='weight_not_verified'
        result.append({'adapter':name,'blocked':reason})
    return result
