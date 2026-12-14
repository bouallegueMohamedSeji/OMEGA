"""The foreground Windows review desk. Tk is confined to the main thread."""
import json
import queue
import sqlite3
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from contextlib import closing

from omega import controller, database, resources, review, tasks
from omega.adapters import base, deterministic
from omega.types import Blocked, CLOUD, IDLE, TERMINAL
from omega.vessel import clean, reason

NAV, NAV2, PRIMARY = '#132437', '#20374e', '#006e63'
BG, PAPER, LINE = '#f0f3f7', '#ffffff', '#dce3eb'
INK, MUTED, MINT, AMBER = '#17283c', '#526679', '#80e4cb', '#99551b'
ACTIONS = {'Ask a model': None, **{review.LABELS[t]: t for t in deterministic.TOOLS}}
SAMPLE = 'Plan the work.\nCheck the result.\nKeep the evidence.'


def font(px=14, bold=False):
    return ('Segoe UI', -px, 'bold' if bold else 'normal')


def label(parent, text, size=14, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, font=font(size, bold), fg=color, bg=parent['bg'],
                    anchor='w', justify='left', bd=0, padx=0, pady=0, **kw)


def button(parent, text, command, bg='#e8eef4', fg=INK, **kw):
    return tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                     activebackground='#cae8e3', activeforeground=NAV, disabledforeground='#899bab',
                     relief='flat', bd=0, padx=13, pady=8, font=font(13, True), cursor='hand2',
                     # Visible keyboard focus: a 2 px ring that only shows when the button has focus.
                     highlightthickness=2, highlightcolor=PRIMARY if parent.cget('bg') != NAV else MINT,
                     highlightbackground=parent.cget('bg'), takefocus=1, **kw)


def editor(parent, height=4, read=False):
    wrap=tk.Frame(parent, bg=LINE, padx=1, pady=1)
    wrap.pack(fill='both', expand=True, pady=(7, 8))
    box=tk.Text(wrap, height=height, width=1, wrap='word', undo=not read, bd=0,
                highlightthickness=0, bg='#f8fafc' if read else PAPER, fg=INK,
                padx=12, pady=10, font=font(15), spacing2=2, insertbackground=PRIMARY,
                selectbackground='#93dacc', selectforeground=INK, state='disabled' if read else 'normal')
    scroll=ttk.Scrollbar(wrap, orient='vertical', command=box.yview,style='Desk.Vertical.TScrollbar')
    def scrollstate(first,last):
        if float(first)<=0 and float(last)>=1:
            scroll.pack_forget()
        elif not scroll.winfo_manager():
            scroll.pack(side='right',fill='y',before=box)
        scroll.set(first,last)
    box.configure(yscrollcommand=scrollstate)
    box.pack(fill='both', expand=True)
    return box


def replace(box, text, readonly=True):
    box.configure(state='normal')
    box.delete('1.0', 'end')
    box.insert('1.0', clean(text))
    box.edit_reset()
    box.configure(state='disabled' if readonly else 'normal')


def readable(tool, raw):
    if not tool:
        return raw
    obj = json.loads(raw)
    if tool == 'stats':
        return (f"{obj['words']} words     {obj['characters']} characters     "
                f"{obj['lines']} lines     {obj['utf8_bytes']} UTF-8 bytes")
    if tool == 'sha256':
        return obj['sha256']
    if tool == 'lines':
        return '\n'.join(obj['sorted_unique'])
    if tool == 'frequencies':
        return '\n'.join(f'{v:>4}    {k}' for k, v in obj.items())
    return json.dumps(obj['canonical'], indent=2, ensure_ascii=False)


def confirm_cloud(window, draft, cfg):
    """One immutable draft. Escape and window close both decline."""
    dialog = tk.Toplevel(window, bg=PAPER, padx=24, pady=20)
    dialog.transient(window)
    dialog.title('Review one public request')
    dialog.geometry(f'660x480+{window.winfo_rootx()+80}+{window.winfo_rooty()+50}')
    dialog.minsize(490, 380)
    label(dialog, 'Send one request to ' + draft.destination(cfg) + '?', 19, INK, True).pack(fill='x')
    label(dialog, 'Full prompt supplied by Omega', 13, MUTED).pack(fill='x', pady=(9, 0))
    body = editor(dialog, 5, True)
    payload = base.compose(draft.route, 'text', draft.text)
    replace(body, payload)
    check = tk.BooleanVar(dialog, False)
    clicked = []
    tk.Checkbutton(dialog, text='All text is public, usage is included and paid overages are off.',
                   bg=PAPER, fg=INK, activebackground=PAPER, variable=check,
                   wraplength=430, justify='left', font=font()).pack(anchor='w', pady=9)
    bottom=tk.Frame(dialog, bg=PAPER)
    bottom.pack(fill='x')

    def approve():
        if check.get():
            clicked.append(True)
            dialog.destroy()

    send = button(bottom, 'Send once', approve, PRIMARY, PAPER, state='disabled')
    send.pack(side='right')
    check.trace_add('write', lambda *_: send.configure(state='normal' if check.get() else 'disabled'))
    deny=button(bottom, 'Go back', dialog.destroy)
    deny.pack(side='left')
    dialog.bind('<Escape>', lambda e: dialog.destroy())
    dialog.protocol('WM_DELETE_WINDOW', dialog.destroy)
    dialog.grab_set()
    deny.focus_set()
    window.wait_window(dialog)
    return bool(clicked)


class Desk:
    def __init__(self, window, root, cfg, db):
        self.w, self.root, self.cfg, self.db = window, root, cfg, db
        self.key = self.live = self.opened = self.plan = self.block = None
        self.busy = self.closing = self.stopping = False
        self.events = queue.Queue()
        self.routes = {'Local  /  '+m: m for m in cfg['resources']['models']}
        self.routes.update({'Cloud  /  '+review.LABELS[p]: p for p in CLOUD})
        window.title('Omega  ·  Review Desk')
        window.configure(bg=BG)
        window.geometry(f'{min(1160,window.winfo_screenwidth()-40)}x{min(768,window.winfo_screenheight()-94)}')
        window.minsize(900, 630)
        style=ttk.Style(window)
        if 'clam' in style.theme_names():
            style.theme_use('clam')
        self.icon=tk.PhotoImage(width=32,height=32,master=window)
        self.icon.put(NAV,to=(0,0,32,32))
        for x,y,x2,y2 in [(10,5,22,8),(7,8,11,11),(21,8,25,11),(5,11,9,20),
                           (23,11,27,20),(8,19,12,24),(20,19,24,24),(5,24,14,27),(18,24,27,27)]:
            self.icon.put(MINT,to=(x,y,x2,y2))
        window.iconphoto(True,self.icon)
        style.layout('Desk.Treeview',[('Treeview.treearea',{'sticky':'nsew'})])
        style.layout('Desk.Vertical.TScrollbar',[('Vertical.Scrollbar.trough',{'sticky':'ns','children':[
            ('Vertical.Scrollbar.thumb',{'sticky':'nswe','expand':'1'})]})])
        style.configure('Desk.Vertical.TScrollbar',background='#b4c9d7',troughcolor=BG,
                        borderwidth=0,arrowsize=8,gripcount=0)
        style.configure('TCombobox', padding=6, font=font(13), arrowsize=13, bordercolor=LINE)
        style.map('TCombobox',fieldbackground=[('readonly',PAPER)],foreground=[('readonly',INK)])
        style.configure('Desk.Treeview', background=NAV, fieldbackground=NAV, foreground='#d4e0ec',
                        borderwidth=0, relief='flat', rowheight=43, font=font(13))
        style.map('Desk.Treeview',background=[('selected',NAV2)], foreground=[('selected',MINT)])
        self.make_sidebar()
        self.make_header()
        self.make_workspace()
        self.w.protocol('WM_DELETE_WINDOW', self.close)
        self.w.bind('<Control-n>', lambda e: self.new())
        self.w.bind('<Control-Return>', lambda e: self.preview())
        self.w.bind('<F5>', lambda e: self.refresh())
        self.input.bind('<Tab>', self.tab_out)
        self.input.bind('<Control-Return>', self.preview_key)
        self.input.bind('<<Modified>>', self.changed)
        self.input.edit_modified(False)
        self.reload()
        self.reset_plan()
        self.input.focus_set()
        self.refresh()
        self.poll_id = self.w.after(65, self.poll)

    def preview_key(self,event):
        self.preview()
        return 'break'

    @staticmethod
    def tab_out(event):
        event.widget.tk_focusNext().focus_set()
        return 'break'

    def make_sidebar(self):
        side=tk.Frame(self.w, bg=NAV, width=221)
        side.pack(side='left', fill='y')
        side.pack_propagate(False)
        label(side, 'Ω   O M E G A', 20, MINT, True).pack(fill='x', padx=21, pady=(24, 3))
        label(side, 'Review Desk   /   4.1', 13, '#bed0df').pack(fill='x', padx=22)
        self.fresh = button(side, '+   New request', self.new, MINT, NAV)
        self.fresh.pack(fill='x', padx=16, pady=24)
        self.count=label(side, 'TASKS', 11, '#a6bed0', True)
        self.count.pack(fill='x', padx=18, pady=(0,7))
        self.tree=ttk.Treeview(side, columns=('row',), show='', style='Desk.Treeview', selectmode='browse')
        self.tree.column('row', width=192, minwidth=90)
        self.tree.pack(fill='both', expand=True, padx=9)
        self.tree.tag_configure('needs', foreground='#ffcc88')
        self.tree.bind('<<TreeviewSelect>>', self.selected)
        label(side, 'Owner   /   You\nOne foreground worker', 13, '#bdd1e2').pack(fill='x', padx=18, pady=19)

    def make_header(self):
        top=tk.Frame(self.w, bg=PAPER, padx=20, pady=13)
        top.pack(fill='x')
        self.stopbtn=button(top,'Stop',self.stop,'#f9e9e6','#ac4031',state='disabled')
        self.stopbtn.pack(side='right')
        self.refreshbtn=button(top,'Refresh',self.refresh)
        self.refreshbtn.pack(side='right',padx=8)
        self.gpu=label(top,'Checking local resources…',13,MUTED,True)
        self.gpu.pack(side='left',fill='x',expand=True)
        foot=tk.Frame(self.w,bg=BG)
        foot.pack(side='bottom',fill='x')
        self.notice=label(foot,'',13,MUTED,wraplength=640)
        self.notice.pack(fill='x',padx=19,pady=(7,13))

    def make_workspace(self):
        area=tk.Frame(self.w,bg=BG)
        area.pack(fill='both',expand=True,padx=16,pady=(16,0))
        area.columnconfigure(0,weight=1)
        area.columnconfigure(1,minsize=249)
        area.rowconfigure(0,weight=1)
        right=tk.Frame(area,bg=PAPER,padx=16,pady=17,width=248)
        right.grid(row=0,column=1,sticky='nsew',padx=(13,0))
        right.pack_propagate(False)
        label(right,'Evidence',19,INK,True).pack(fill='x')
        self.badge=label(right,'No selection',13,PRIMARY,True)
        self.badge.pack(fill='x',pady=(13,6))
        self.info=label(right,'Select a task to see its checks.',14,MUTED,wraplength=211)
        self.info.pack(fill='x')
        self.showbtn=button(right,'Open saved answer',self.reveal,state='disabled')
        self.showbtn.pack(fill='x',pady=(14,6))
        self.acceptbtn=button(right,'Accept answer',self.accept,state='disabled')
        self.acceptbtn.pack(fill='x')
        self.resumebtn=button(right,'Resume locally',self.resume)
        self.cancelbtn=button(right,'Cancel task',self.cancel,'#f8ece9','#a73b30')
        self.detail=label(right,'Checks are recorded locally.\nA model can still be wrong.',13,MUTED,wraplength=211)
        self.detail.pack(side='bottom',fill='x',pady=(8,0))
        self.copybtn=button(right,'Copy task ID',self.copyid,state='disabled')
        self.copybtn.pack(side='bottom',fill='x')

        center=tk.Frame(area,bg=BG)
        center.grid(row=0,column=0,sticky='nsew')
        center.columnconfigure(0,weight=1)
        center.rowconfigure(0,weight=3,minsize=305)
        center.rowconfigure(1,weight=2,minsize=130)
        box=tk.Frame(center,bg=PAPER,padx=18,pady=15)
        box.grid(row=0,column=0,sticky='nsew')
        row=tk.Frame(box,bg=PAPER)
        row.pack(fill='x')
        self.samplebtn=button(row,'Try an example',self.example,'#e4f6f0',PRIMARY)
        self.samplebtn.pack(side='right')
        label(row,'New request',20,INK,True).pack(side='left')
        label(box,'General text only. Keep private material out.',13,MUTED).pack(fill='x',pady=(4,11))
        selectors=tk.Frame(box,bg=PAPER)
        selectors.pack(fill='x')
        self.pickers=[]
        for i,(name,options,initial) in enumerate([
                ('Task',ACTIONS,'Ask a model'),('Destination',self.routes,next(iter(self.routes))),
                ('Mode',self.cfg['modes'],self.cfg['omega']['default_mode'])]):
            selectors.columnconfigure(i,weight=(3,4,3)[i],uniform='picks')
            label(selectors,name,12,MUTED,True).grid(row=0,column=i,sticky='w',pady=(0,4))
            combo=ttk.Combobox(selectors,values=list(options),state='readonly',width=1,font=font(13))
            combo.set(initial)
            combo.grid(row=1,column=i,sticky='ew',padx=(0,5 if i!=2 else 0))
            combo.bind('<<ComboboxSelected>>', self.reset_plan)
            self.pickers.append(combo)
        self.kind,self.destination,self.mode=self.pickers
        controls=tk.Frame(box,bg=PAPER)
        controls.pack(side='bottom',fill='x')
        self.runbtn=button(controls,'Review plan',self.preview,PRIMARY,PAPER)
        self.runbtn.pack(side='right')
        self.savebtn=button(controls,'Queue locally',self.save)
        self.hint=label(box,'',13,MUTED,wraplength=395)
        self.hint.pack(side='bottom',fill='x',pady=(0,8))
        self.hint.bind('<Configure>',lambda e:self.hint.configure(wraplength=max(200,e.width-4)))
        self.shortcut=label(controls,'Ctrl + Enter   ·   Preview',12,MUTED)
        self.shortcut.pack(side='left')

        self.input=editor(box,5)
        bottom=tk.Frame(center,bg=PAPER,padx=18,pady=13)
        bottom.grid(row=1,column=0,sticky='nsew',pady=(13,0))
        self.heading=label(bottom,'01   Plan     /     02   Run     /     03   Check',15,PRIMARY,True)
        self.heading.pack(fill='x')
        self.output=editor(bottom,3,True)
        replace(self.output,'Type a request above or try an example. Review the destination before running it.')

    def notify(self, text, bad=False):
        self.notice.configure(text=clean(text),fg=AMBER if bad else MUTED)

    def draft(self):
        route=ACTIONS[self.kind.get()] or self.routes.get(self.destination.get(),'gemma')
        return review.Draft(route,self.mode.get(),self.input.get('1.0','end-1c'))

    def changed(self, event=None):
        if self.input.edit_modified():
            self.input.edit_modified(False)
            self.reset_plan()

    def reset_plan(self, event=None):
        if self.plan and self.heading.cget('text').startswith('01   Plan   /'):
            self.heading.configure(text='Request changed')
            replace(self.output,'Review your updated draft before running it.')
        self.plan = self.block = None
        self.savebtn.pack_forget()
        self.shortcut.pack(side='left')
        self.runbtn.configure(text='Review plan',command=self.preview,state='disabled' if self.busy else 'normal')
        if ACTIONS[self.kind.get()]:
            if self.destination.get() in self.routes:
                self.previous_route=(self.destination.get(),self.mode.get())
            self.destination.set('Built-in tool')
            self.mode.set('offline')
        elif self.destination.get() not in self.routes:
            self.destination.set(self.previous_route[0])
            self.mode.set(self.previous_route[1])
        draft=self.draft()
        if not draft.tool and self.mode.get() in ('local','offline') and self.routes[self.destination.get()] in CLOUD:
            self.destination.current(0)
            draft=self.draft()
        eligible = [name for name,key in self.routes.items() if self.mode.get() not in ('local','offline') or key not in CLOUD]
        self.destination.configure(values=eligible,state='disabled' if draft.tool or self.busy else 'readonly')
        self.mode.configure(state='disabled' if draft.tool or self.busy else 'readonly')
        self.hint.configure(text=draft.destination(self.cfg) + ('   ·   Approval required' if draft.cloud else ''),
                            fg=AMBER if draft.cloud else MUTED)

    def new(self):
        if self.busy:
            return
        if self.input.get('1.0','end-1c').strip() and not self.ask('New request','Clear the current draft?'):
            return
        self.tree.selection_remove(*self.tree.selection())
        self.key=self.opened=None
        self.kind.current(0)
        self.destination.current(0)
        self.mode.set(self.cfg['omega']['default_mode'])
        replace(self.input,'',False)
        replace(self.output,'Start with a general text request. No attachments are sent.')
        self.heading.configure(text='01   Plan     /     02   Run     /     03   Check')
        self.reset_plan()
        self.evidence()
        self.input.focus_set()
        self.notify('New draft. Saved results remain in your task history.')

    def example(self):
        if self.busy:
            return
        if self.input.get('1.0','end-1c').strip() and not messagebox.askyesno(
                'Try the example','Replace the current draft with the word count example?',default='no',parent=self.w):
            return
        replace(self.input,'',False)
        self.new()
        self.kind.set('Word count')
        replace(self.input,SAMPLE,False)
        self.mode.set('offline')
        self.reset_plan()
        self.notify('Click Review plan, then Run locally. This example needs no model or internet.')

    def reload(self):
        items=review.board(self.db)
        self.tree.delete(*self.tree.get_children())
        for item in items:
            k=item['id']
            state=item['status']
            short={'VERIFYING':'Review','COMPLETED':'Done','CANCELLED':'Cancelled','WAITING_RESOURCE':'Waiting',
                   'RECOVERY_REQUIRED':'Reconcile','CANCEL_REQUESTED':'Stopping'}.get(state,state.title().replace('_',' '))
            self.tree.insert('', 'end', iid=k, values=(f"  {short}  ·  {item['route']}  {k[:5]}",),
                             tags=('needs',) if state not in TERMINAL else ())
        self.count.configure(text=f"TASKS    /    {sum(r['status'] not in TERMINAL for r in items)} open")
        if self.key and self.tree.exists(self.key):
            self.tree.selection_set(self.key)
            self.tree.see(self.key)
        self.evidence()

    def selected(self, event=None):
        selection=self.tree.selection()
        if not selection or selection[0]==self.key:
            return
        if self.busy:
            if self.key and self.tree.exists(self.key):
                self.tree.selection_set(self.key)
            else:
                self.tree.selection_remove(*selection)
            return
        self.key=selection[0]
        self.opened=None
        self.reset_plan()
        self.evidence()
        self.heading.configure(text='Task   /   '+self.key[:8])
        replace(self.output,'Select Open saved answer to read a completed request. Your draft above is separate.')
        self.notify('Only task metadata has been loaded.')

    def evidence(self):
        self.acceptbtn.configure(bg='#e8eef4',fg=INK)
        self.cancelbtn.pack_forget()
        self.resumebtn.pack_forget()
        for b in (self.copybtn,self.showbtn,self.acceptbtn):
            b.configure(state='disabled')
        if not self.key:
            self.badge.configure(text='Waiting for a task',fg=MUTED)
            self.info.configure(text='Run a request or choose a saved task. The checks and next step will appear here.')
            return
        data=review.proof(self.db,self.key)
        status=data['status']
        self.badge.configure(text=status.replace('_',' ').title(),
                             fg=PRIMARY if status=='COMPLETED' else AMBER)
        self.info.configure(text=clean('\n\n'.join(review.describe(data).splitlines()[1:-1])+'\n\n'+data['next']))
        self.copybtn.configure(state='normal')
        if self.busy:
            return
        if data['artifact_sha256']:
            self.showbtn.configure(state='normal')
        if (data['verdict']=='structure_only' and status=='VERIFYING' and
                self.opened==(self.key,data['artifact_sha256'])):
            self.acceptbtn.configure(state='normal',bg=PRIMARY,fg=PAPER)
        if data['local_resume']:
            self.resumebtn.pack(fill='x',pady=(6,0))
        if status in IDLE or status=='VERIFYING' or status=='RUNNING':
            self.cancelbtn.pack(fill='x',pady=(6,0))

    def copyid(self):
        if self.key:
            self.w.clipboard_clear()
            self.w.clipboard_append(self.key)
            self.notify('Task ID copied.')

    def reveal(self):
        if not self.key or self.busy:
            return
        self.opened=None
        self.evidence()
        try:
            data=review.proof(self.db,self.key)
            raw,digest=review.open_checked(self.db,self.root,self.key)
            replace(self.output,readable(data['tool'],raw))
            self.opened=(self.key,digest)
            self.heading.configure(text='Result   /   '+self.key[:8])
            self.notify('Checkpoint verified. '+('Local calculation repeated.' if data['tool'] else
                        'Check the answer yourself before accepting it.'))
        except (Blocked,OSError,ValueError,RecursionError) as err:
            replace(self.output,'Unable to verify the saved answer. Acceptance is locked.')
            self.notify(reason(str(err)) if isinstance(err,Blocked) else 'Check failed',True)
            self.badge.configure(text='Check failed',fg=AMBER)
            self.info.configure(text='Could not verify this saved result. Check the original task before proceeding.')
            return
        self.evidence()

    def ask(self,title,text):
        return messagebox.askyesno(title,text,default='no',parent=self.w)

    def accept(self):
        if self.busy or not self.key or not self.opened:
            return
        if self.ask('Accept this answer?',f'Confirm you reviewed task {self.key[:8]}. This records your judgement.'):
            try:
                review.accept_opened(self.db,self.root,self.key,self.opened)
                self.notify('Your acceptance has been recorded.')
            except (Blocked,ValueError,OSError):
                self.opened=None
                self.notify('The result needs to be checked again.',True)
            self.reload()

    def cancel(self):
        if self.busy or not self.key:
            return
        if self.ask('Cancel task?',f'Cancel {self.key[:8]}? The task record stays in the journal.'):
            try:
                tasks.cancel(self.db,self.key)
                self.notify('Cancellation requested. Review the final status.')
            except Blocked as e:
                self.notify(reason(str(e)),True)
            self.reload()

    def start(self, operation, job, draft=None):
        if self.busy:
            return
        self.busy=True
        for b in (self.fresh,self.samplebtn,self.runbtn,self.savebtn,self.refreshbtn,*self.pickers):
            b.configure(state='disabled')
        self.input.configure(state='disabled')
        self.evidence()
        self.stopbtn.configure(state='normal' if self.live else 'disabled')
        self.notify({'run':'Running one task…','preview':'Checking the destination…','gpu':'Checking resources…'}[operation])

        def work():
            try:
                result=job()
                self.events.put((operation,draft,result,None))
            except Exception as err:
                # No raw worker diagnostics, request bodies or credentials in the UI.
                why=reason(str(err)) if isinstance(err,Blocked) else type(err).__name__+' — check the task before retrying.'
                self.events.put((operation,draft,None,why))
        self.worker=threading.Thread(target=work,name='omega-foreground')
        self.worker.start()

    def refresh(self):
        if self.busy:
            return
        self.reset_plan()
        self.reload()
        self.start('gpu',resources.telemetry)

    def preview(self):
        if self.busy:
            return
        self.reset_plan()
        draft=self.draft()
        if not draft.text.strip():
            self.notify('Type a request or click Try an example.',True)
            self.input.focus_set()
            return
        if clean(draft.text)!=draft.text:
            self.notify('Remove hidden control characters from the request.',True)
            return

        def check():
            with closing(database.connect(self.root)) as db:
                return draft.preflight(self.root,self.cfg,db)
        self.start('preview',check,draft)

    def offer(self,draft,block):
        if draft!=self.draft():
            self.reset_plan()
            return
        self.plan,self.block=draft,block
        self.opened=None
        self.key=None
        self.tree.selection_remove(*self.tree.selection())
        self.evidence()
        self.heading.configure(text='01   Plan   /   '+draft.destination(self.cfg))
        check='Repeat the calculation locally' if draft.tool else 'Verify format, then wait for your decision'
        state=reason(block) if block else 'Confirm public usage before sending' if draft.cloud else 'Ready for this request'
        replace(self.output,'1   '+state+'\n2   Run one text task\n3   '+check)
        self.hint.configure(text=state,fg=AMBER if block or draft.cloud else PRIMARY)
        self.runbtn.configure(text='Check again' if block else 'Review cloud send' if draft.cloud else 'Run locally',
                              command=self.preview if block else self.run)
        if not draft.cloud and not draft.tool:
            self.shortcut.pack_forget()
            self.savebtn.pack(side='left')
        self.notify('Nothing sent. You can edit the draft or queue it locally.' if block and not draft.cloud else
                    'No task created yet. Editing any field clears this plan.')

    def save(self):
        self.run(enqueue=True)

    def run(self,enqueue=False):
        if self.busy:
            return
        d=self.plan
        if not d or d!=self.draft() or (self.block and not enqueue):
            self.reset_plan()
            self.notify('Review this draft before running it.',True)
            return
        if enqueue and (d.cloud or d.tool):
            return
        allowed=False
        if d.cloud:
            if not confirm_cloud(self.w,d,self.cfg):
                self.notify('Declined. Nothing sent.')
                return
            allowed=True
        try:
            self.key=d.queue(self.root,self.cfg,self.db,approved=allowed)
        except (Blocked,ValueError,OSError,sqlite3.Error) as err:
            self.notify(reason(str(err)) if isinstance(err,Blocked) else 'Could not save the request. Check the queue.',True)
            return
        self.opened=None
        self.reset_plan()
        self.reload()
        if enqueue:
            self.heading.configure(text='Queued   /   '+self.key[:8])
            replace(self.output,'Saved on this PC. Choose Resume locally when ready. No automatic retries.')
            self.notify('Queued. No model was started.')
        else:
            self.execute(self.key,(d.route,) if d.cloud else ())

    def resume(self):
        if self.busy or not self.key:
            return
        data=review.proof(self.db,self.key)
        if not data['local_resume']:
            self.notify('This task cannot be resumed here. Check its saved policy.',True)
            return
        spec=json.loads(tasks.get(self.db,self.key)['policy_snapshot'])
        if self.ask('Resume on this PC?',f"Task {self.key[:8]} will run with its saved {spec['tool'] or spec['model']} / {spec['mode']} settings."):
            self.reset_plan()
            self.execute(self.key,())

    def execute(self,key,confirmed):
        self.live=key
        self.opened=None
        self.heading.configure(text='02   Running   /   '+key[:8])
        replace(self.output,'Working in the foreground. Stop requests cancellation for this task only.')

        def dispatch():
            with closing(database.connect(self.root)) as db:
                return controller.dispatch(db,self.root,self.cfg,key,confirmed)
        self.start('run',dispatch)

    def stop(self):
        if not self.live or self.stopping:
            return
        self.stopping=True
        self.stopbtn.configure(state='disabled')
        try:
            tasks.cancel(self.db,self.live)
            self.notify('Stopping… Waiting for the controller to confirm.',True)
        except (Blocked,sqlite3.Error):
            self.notify('Stop could not be confirmed. Check the final task state.',True)

    def close(self):
        if self.busy:
            if self.live and not self.ask('Stop and close?', 'Request a stop and wait for the foreground worker to exit?'):
                return
            self.closing=True
            self.stop()
            return
        self.w.after_cancel(self.poll_id)
        self.w.destroy()

    def poll(self):
        self.poll_id=self.w.after(65,self.poll)
        try:
            op,draft,value,error=self.events.get_nowait()
        except queue.Empty:
            return
        self.worker.join()
        stopped=self.stopping
        self.stopping=self.busy=False
        self.live=None
        if self.closing:
            self.close()
            return
        for b in (self.fresh,self.samplebtn,self.refreshbtn,self.savebtn):
            b.configure(state='normal')
        self.input.configure(state='normal')
        self.kind.configure(state='readonly')
        self.stopbtn.configure(state='disabled')
        self.reset_plan()
        self.reload()
        if error:
            self.notify(error,True)
            if op=='run':
                self.heading.configure(text='Check task   /   '+self.key[:8])
                replace(self.output,'Inspect the task status before trying again.')
        elif op=='gpu':
            why=resources.admission(value,self.cfg['resources'],'gemma')
            free='unknown' if value['vram'] is None else f"{value['vram']/1024:.1f} GiB free"
            self.gpu.configure(text=f"GPU  ·  {free}     |     "+('Local model on hold' if why else 'Local preflight available'),
                               fg=AMBER if why else PRIMARY)
            self.notify((reason(why)+' Text tools still work.' if why else 'Ready. No cloud request has been sent.'))
        elif op=='preview':
            self.offer(draft,value)
        else:
            self.heading.configure(text='03   Check   /   '+self.key[:8])
            data=review.proof(self.db,self.key)
            if data['artifact_sha256'] and not stopped and data['status'] in ('COMPLETED','VERIFYING'):
                self.reveal()
            else:
                replace(self.output,review.describe(data))
                self.notify('Check the final status before continuing.' if stopped else data['next'],True)


def launch(root,cfg,db):
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text at 125-200% scaling
    except (AttributeError,OSError):pass
    window=tk.Tk()
    Desk(window,root,cfg,db)
    window.mainloop()
    return 0
