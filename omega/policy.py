from omega.types import Blocked,CLOUD,LOCAL
from omega.redaction import looks_sensitive
from omega.adapters.deterministic import TOOLS

def validate(spec,prompt,cfg):
    if not prompt.strip() or len(prompt.encode())>24000:raise Blocked('literal_input_1_to_24000_bytes')
    if looks_sensitive(prompt):raise Blocked('sensitive_input')
    cls=spec['classification']
    if cls not in ('general','public','private') or cls in cfg['policies']['disabled_classes']:raise Blocked('class_excluded')
    if spec['mode'] not in cfg['modes']:raise Blocked('unknown_mode')
    if spec['tool'] and spec['tool'] not in TOOLS:raise Blocked('tool_unknown')
    if spec['model'] not in cfg['resources']['models']:raise Blocked('model_not_approved')
    if len(set(spec['included'])-set(CLOUD)):raise Blocked('invalid_billing_scope')
    if spec['included'] and (cls!='public' or spec['mode'] in ('local','offline')):raise Blocked('cloud_scope_conflict')
    if cls=='private' and not spec['tool']:raise Blocked('private_inference_isolation_unverified')
    if spec['tool'] and spec['provider']!='auto':raise Blocked('tool_provider_conflict')
    if spec['provider']!='auto':
        why=denied(spec,spec['provider'],cfg)
        if why:raise Blocked(why)

def denied(s,provider,cfg):
    if s['classification']=='protected': return 'class_excluded'
    if provider=='deterministic':return None if s['tool'] in TOOLS else 'tool_unknown'
    if s['classification']=='private':return 'private_inference_isolation_unverified'
    if provider not in CLOUD+LOCAL:return 'adapter_disabled'
    if s['mode']=='offline' and provider!='llamacpp':return 'offline_only'
    if s['mode']=='local' and provider not in LOCAL:return 'local_only'
    if provider in CLOUD:
        if s['classification']!='public' or 'public' not in cfg['policies']['cloud_classes']:return 'public_only'
        if provider not in s['included']:return 'included_usage_unconfirmed'
    if provider=='ollama' and not s['shared_ollama']:return 'shared_service_not_selected'
    return None
