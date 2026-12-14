"""All simulations use synthetic inputs and independent temporary journals."""
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import closing
from omega import config,database,tasks,controller,policy
import json,shutil,sys,os

class Case(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(prefix='omega-test-')
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()  # %TEMP% may be an 8.3 short path
        for d in ('state','artifacts','backups'):(self.root/d).mkdir()
        shutil.copytree(config.ROOT/'config',self.root/'config')
        self.cfg=config.load(self.root)
        self.db=database.connect(self.root)
        self.addCleanup(self.db.close)
        self.spec=dict(mode='balanced',classification='general',tool='stats',provider='auto',
            model='gemma',included=[],expect='text',shared_ollama=False)

    def pretend_local_installed(self):
        """Make llama.cpp and its weight look present, so tests do not depend on this machine."""
        fake='C:/fixture/llama-cli.exe'
        for target in ('omega.discovery.executable','omega.adapters.base.executable'):
            self.enterContext(patch(target,return_value=fake))
        for target in ('omega.discovery.weight','omega.adapters.llamacpp.weight'):
            self.enterContext(patch(target,return_value=Path('C:/fixture/model.gguf')))

    def create(self,text='alpha beta',**override):
        spec={**self.spec,**override}
        policy.validate(spec,text,self.cfg)
        return tasks.create(self.db,self.root,text,spec)

    def dispatch(self,key,confirmed=()):
        return controller.dispatch(self.db,self.root,self.cfg,key,confirmed)

    def cloud(self,*routes):
        return self.create(tool=None,classification='public',included=list(routes))

    def sql(self,query,*args):return self.db.execute(query,args).fetchone()[0]
