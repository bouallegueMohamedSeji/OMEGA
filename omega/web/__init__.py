"""Omega in a browser window. Stdlib only, loopback only, alive only while its console is open.

Same rules as the Desk: one worker, the exact cloud payload is confirmed per send, acceptance needs the opened answer.
"""
import hashlib,hmac,json,os,secrets,sqlite3,subprocess,threading,time,webbrowser
from contextlib import closing
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from omega import checkpoints,cli,controller,database,diagnostics,messages,resources,review,tasks
from omega.adapters import base,deterministic
from omega.types import Blocked,CLOUD,IDLE

STATIC=Path(__file__).parent
FILES={'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),'/app.css':('app.css','text/css')}
MODES={'private':'local','balanced':'balanced','best':'deep'}  # three user-facing choices over the eight modes
MAX_BODY=131072
APPROVAL_SECONDS=300


def problem(code):
    text,button,action=messages.explain(code)
    return {'code':code,'message':text,'button':button,'action':action}


class Worker:
    """At most one dispatch at a time, matching max_workers = 1."""
    def __init__(self,root,cfg):
        self.root,self.cfg=root,cfg
        self.lock=threading.Lock()
        self.thread=None
        self.key=None
        self.error=None

    def busy(self):
        return bool(self.thread and self.thread.is_alive())

    def start(self,key,confirmed):
        with self.lock:
            if self.busy():raise Blocked('worker_busy')
            self.key,self.error=key,None
            self.thread=threading.Thread(target=self.run,args=(key,confirmed),name='omega-web-worker',daemon=True)
            self.thread.start()

    def run(self,key,confirmed):
        try:
            with closing(database.connect(self.root)) as db:
                controller.dispatch(db,self.root,self.cfg,key,confirmed)
        except Blocked as e:self.error=str(e)
        except Exception as e:self.error=type(e).__name__  # no raw worker output in the UI


class App:
    def __init__(self,root,cfg):
        self.root,self.cfg=root,cfg
        self.token=secrets.token_urlsafe(32)
        self.worker=Worker(root,cfg)
        self.opened={}  # task id -> artifact hash the user fetched through this window
        self.approvals={}  # one-time code -> (draft digest, expiry); issued only with a cloud plan the page displayed

    def db(self):
        return closing(database.connect(self.root))

    def title(self,db,task):
        try:text=checkpoints.read(self.root,task['objective_ref'],task['objective_hash'])
        except (OSError,ValueError):return '(request unreadable)'
        line=text.strip().splitlines()[0] if text.strip() else ''
        return line[:80]+('…' if len(line)>80 or '\n' in text.strip() else '')

    def draft(self,body):
        route,mode,text=body.get('route'),MODES.get(body.get('mode')),body.get('text')
        if not isinstance(text,str) or mode is None:raise Blocked('check_request_length')
        if route not in (*CLOUD,*deterministic.TOOLS,*self.cfg['resources']['models']):raise Blocked('choose_model_from_list')
        if route in deterministic.TOOLS:mode='offline'
        return review.Draft(route,mode,text)

    # --- endpoints -----------------------------------------------------------------------------------------
    def status(self):
        with self.db() as db:
            providers={p['adapter']:{'installed':p['installed'],'block':p['block'],
                       'message':problem(p['block'])['message'] if p['block'] else None} for p in diagnostics.providers(db,self.cfg)}
        conf=self.cfg['resources']
        return {'gpu':resources.telemetry(),'providers':providers,
                'models':{k:{'tag':v['tag'],'cap':resources.local_cap(conf,k)} for k,v in conf['models'].items()},
                'tools':{t:review.LABELS[t] for t in deterministic.TOOLS},
                'cloud':{p:review.LABELS[p] for p in CLOUD},'cloud_cap':24000,
                'attempt_seconds':self.cfg['omega']['attempt_seconds'],
                'busy':self.worker.busy(),'running':self.worker.key if self.worker.busy() else None}

    def board(self):
        with self.db() as db:
            rows=review.board(db)
            for r in rows:
                t=tasks.get(db,r['id'])
                r['title']=self.title(db,t)
                r['message']=problem(r['status'])['message']
            return rows

    def plan(self,body):
        d=self.draft(body)
        with self.db() as db:
            try:block=d.preflight(self.root,self.cfg,db)
            except Blocked as e:block=str(e)
        cap=24000 if d.cloud or d.tool else resources.local_cap(self.cfg['resources'],d.route)
        out={'blocked':problem(block) if block else None,'destination':d.destination(self.cfg),
             'bytes':len(d.text.encode()),'cap':cap,'cloud':d.cloud}
        if d.cloud:
            out['payload']=base.compose(d.route,'text',d.text)
            if not block:
                code=secrets.token_urlsafe(16)
                self.approvals[code]=(self.digest(d),time.monotonic()+APPROVAL_SECONDS)
                out['approval']=code
        return out

    @staticmethod
    def digest(d):
        return hashlib.sha256(json.dumps([d.route,d.mode,d.text]).encode()).hexdigest()

    def send(self,body):
        d=self.draft(body)
        enqueue=bool(body.get('enqueue'))
        if enqueue and (d.cloud or d.tool):raise Blocked('queue_local_requests_only')
        if self.worker.busy() and not enqueue:raise Blocked('worker_busy')
        approved=False
        if d.cloud:
            # The send must quote a single-use code from a plan of this exact draft, not only a flag the page sets.
            ticket=self.approvals.pop(body.get('approval') if isinstance(body.get('approval'),str) else '',None)
            approved=(body.get('approved') is True and ticket is not None and ticket[0]==self.digest(d)
                      and time.monotonic()<ticket[1])
        with self.db() as db:
            key=d.queue(self.root,self.cfg,db,approved=approved)
        if not enqueue:self.worker.start(key,(d.route,) if d.cloud else ())
        return {'id':key}

    def task(self,key):
        with self.db() as db:
            t=tasks.get(db,key)
            key=t['id']
            data={**cli.summary(db,key),**review.proof(db,key),'title':self.title(db,t)}
            data['message']=problem(t['status'])
            if data.get('reason'):data['reason_message']=problem(data['reason'])
            started=db.execute("SELECT started_at FROM attempts WHERE task_id=? ORDER BY rowid DESC LIMIT 1",(key,)).fetchone()
            data['running']=self.worker.busy() and self.worker.key==key
            if data['running'] and started:
                data['elapsed']=(datetime.now(timezone.utc)-datetime.fromisoformat(started[0])).total_seconds()
            data['limit']=self.cfg['omega']['attempt_seconds']
            data['events']=[{'type':e['event_type'],'at':e['timestamp']} for e in
                            db.execute('SELECT event_type,timestamp FROM events WHERE task_id=? ORDER BY sequence DESC LIMIT 20',(key,))]
            data['worker_error']=problem(self.worker.error) if self.worker.key==key and self.worker.error else None
            data['opened']=self.opened.get(key)==data['artifact_sha256'] and data['artifact_sha256'] is not None
            return data

    def result(self,key):
        with self.db() as db:
            key=tasks.get(db,key)['id']
            answer,digest=review.open_checked(db,self.root,key)
        self.opened[key]=digest
        return {'id':key,'output':answer,'artifact_sha256':digest}

    def act(self,key,verb):
        with self.db() as db:
            key=tasks.get(db,key)['id']
            if verb=='accept':review.accept_opened(db,self.root,key,(key,self.opened.get(key)))
            elif verb=='cancel':tasks.cancel(db,key)
            elif verb=='resume':
                if not review.proof(db,key)['local_resume']:raise Blocked('use_explicit_one_shot_resume_for_external_routes')
                self.worker.start(key,())
            else:raise Blocked('unknown_command_try_help')
        return self.task(key)


def handler(app,origin_hosts):
    class Handler(BaseHTTPRequestHandler):
        server_version='Omega'
        sys_version=''

        def log_message(self,*args):pass  # request paths may contain task ids only, but keep the console quiet

        def reply(self,status,body,kind='application/json',extra=()):
            data=body if isinstance(body,bytes) else json.dumps(body,ensure_ascii=False).encode()
            self.send_response(status)
            for k,v in (('Content-Type',kind+'; charset=utf-8'),('Content-Length',str(len(data))),
                        ('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),('X-Frame-Options','DENY'),
                        ('Referrer-Policy','no-referrer'),
                        ('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; frame-ancestors 'none'"),*extra):
                self.send_header(k,v)
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            if self.headers.get('Host') not in origin_hosts:return False  # DNS rebinding
            cookies=dict(p.strip().split('=',1) for p in (self.headers.get('Cookie') or '').split(';') if '=' in p)
            return hmac.compare_digest(cookies.get('omega_token',''),app.token)

        def route(self,method):
            path=self.path.split('?',1)[0]
            if method=='GET' and self.path.startswith('/?t='):
                if self.headers.get('Host') in origin_hosts and hmac.compare_digest(self.path[4:],app.token):
                    return self.reply(303,b'',extra=(('Location','/'),
                        ('Set-Cookie',f'omega_token={app.token}; HttpOnly; SameSite=Strict; Path=/')))
                return self.reply(403,problem('forbidden'))
            if not self.allowed():return self.reply(403,problem('forbidden'))
            if method=='POST' and self.headers.get('Origin') not in {'http://'+h for h in origin_hosts}:
                return self.reply(403,problem('forbidden'))  # cross-site request
            if method=='GET' and path in FILES:
                name,kind=FILES[path]
                return self.reply(200,(STATIC/name).read_bytes(),kind)
            body={}
            if method=='POST':
                size=int(self.headers.get('Content-Length') or 0)
                if size>MAX_BODY:return self.reply(413,problem('check_request_length'))
                try:body=json.loads(self.rfile.read(size) or b'{}')
                except ValueError:return self.reply(400,problem('check_request_length'))
                if not isinstance(body,dict):return self.reply(400,problem('check_request_length'))
            parts=path.strip('/').split('/')
            try:
                if method=='GET' and path=='/api/status':return self.reply(200,app.status())
                if method=='GET' and path=='/api/board':return self.reply(200,app.board())
                if method=='POST' and path=='/api/plan':return self.reply(200,app.plan(body))
                if method=='POST' and path=='/api/send':return self.reply(200,app.send(body))
                if parts[:2]==['api','task'] and len(parts)==3 and method=='GET':return self.reply(200,app.task(parts[2]))
                if parts[:2]==['api','task'] and len(parts)==4 and method=='GET' and parts[3]=='result':
                    return self.reply(200,app.result(parts[2]))
                if parts[:2]==['api','task'] and len(parts)==4 and method=='POST':return self.reply(200,app.act(parts[2],parts[3]))
                return self.reply(404,problem('unknown_command_try_help'))
            except Blocked as e:
                return self.reply(409 if str(e)=='worker_busy' else 400,problem(str(e)))
            except (ValueError,OSError,sqlite3.Error) as e:
                return self.reply(500,problem(type(e).__name__))

        def do_GET(self):self.route('GET')
        def do_POST(self):self.route('POST')
    return Handler


def serve(root,cfg,port=0):
    app=App(root,cfg)
    server=ThreadingHTTPServer(('127.0.0.1',port),None)
    port=server.server_address[1]
    server.RequestHandlerClass=handler(app,{f'127.0.0.1:{port}',f'localhost:{port}'})
    server.daemon_threads=True
    return server,app,f'http://127.0.0.1:{port}/?t={app.token}'


def open_window(url):
    for base_dir in (os.environ.get('ProgramFiles(x86)'),os.environ.get('ProgramFiles')):
        edge=Path(base_dir or '')/'Microsoft/Edge/Application/msedge.exe'
        if base_dir and edge.is_file():
            subprocess.Popen([str(edge),'--app='+url])
            return
    webbrowser.open(url)


def launch(root,cfg):
    server,app,url=serve(root,cfg)
    open_window(url)
    print('Omega is open in a browser window. Keep this console open; press Ctrl+C here to stop Omega.')
    try:server.serve_forever(poll_interval=.5)
    except KeyboardInterrupt:pass
    finally:server.server_close()
    return 0
