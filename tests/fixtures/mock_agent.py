import subprocess,sys,time,os
if sys.argv[1]=='sleep':
    time.sleep(20)
elif sys.argv[1]=='child':
    p=subprocess.Popen([sys.executable,'-I','-B',__file__,'sleep'])
    print(p.pid,flush=True)
    time.sleep(20)
elif sys.argv[1]=='flood':
    print('x'*70000)
elif sys.argv[1]=='claude':
    print('{"result":"ok","is_error":false}')
else:
    print('{"ok":true}')
