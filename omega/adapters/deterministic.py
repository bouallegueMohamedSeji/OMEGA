import json,hashlib
from collections import Counter
TOOLS=('stats','sha256','json','lines','frequencies')
def execute(tool,text):
    if tool=='stats':
        return {'characters':len(text),'words':len(text.split()),'lines':len(text.splitlines()),'utf8_bytes':len(text.encode())}
    if tool=='sha256':return {'sha256':hashlib.sha256(text.encode()).hexdigest()}
    if tool=='lines':return {'sorted_unique':sorted(set(text.splitlines()))}
    if tool=='frequencies':return dict(Counter(text.casefold().split()).most_common(50))
    if tool=='json':
        value=json.loads(text)
        json.dumps(value,allow_nan=False)
        return {'canonical':value}
    raise ValueError('unsupported tool')
