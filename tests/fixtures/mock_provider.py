def success(*args,**kw):
    return (0,'{"result":"verified","response":"verified","status":"SUCCESS","is_error":false}','',None)
def hard_limit(*args,**kw):
    return (1,'','usage limit reached',None)
def ambiguous(*args,**kw):
    return (1,'','broken pipe',None)
