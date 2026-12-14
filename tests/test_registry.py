from tests import Case,patch,json
from omega import registry

class Registry(Case):
    def test_read_only_workstation_inventory(self):
        items=registry.collect(self.cfg)
        self.assertEqual(len(items),len(set(x[0] for x in items)))
        self.assertIn('tool:stats',{v[0] for v in items})
        self.assertFalse(any('.trash' in v[0] for v in items))
        self.assertTrue(all(x[6] in ('inventory_only','protected') for x in items if x[1]=='skill'))
        self.assertFalse(any('recon' in x[0] or 'recon' in x[2] for x in items if x[6]=='protected'))
    def test_registry_upsert(self):
        data=[('skill:test','skill','test',None,'fixture','f','inventory_only','{}')]
        with patch('omega.registry.collect',return_value=data):
            registry.refresh(self.db,self.cfg)
            registry.refresh(self.db,self.cfg)
        self.assertEqual(1,self.sql('select count(*) from capabilities'))
        self.assertEqual(1,self.sql("select count(*) from events where event_type='skill.discovered'"))

class Isolation(Case):
    def test_protected_skill_hidden(self):
        from omega import skill_catalog
        meta={'scripts':False,'mcp_reference':False,'manual':False,'origin':'hermes','synced':False,'verified':False}
        found=[('hermes:red-team-recon/red-team-recon','red-team-recon','f1',meta),('hermes:notes/notes','notes','f2',meta)]
        with patch('omega.registry.skills',return_value=found),patch('omega.registry.manifests',return_value=[]),\
             patch('omega.registry.mcp',return_value=[]),patch('omega.registry.executable',return_value=None):
            registry.refresh(self.db,self.cfg)
        rows=[dict(r) for r in self.db.execute("select * from capabilities where type='skill'")]
        self.assertNotIn('recon',repr(rows))
        self.assertEqual({'protected','inventory_only'},{r['eligibility'] for r in rows})
        for r in rows:r['metadata']=json.loads(r.pop('metadata_json'))
        self.assertEqual([['notes']],[m['names'] for m in skill_catalog.lookup(rows)['matches']])
    def test_deny_terms_are_whole_words(self):
        for text,hidden in [('hermes:red-team-recon/x',True),('hf.co/BugTraceAI/BugTraceAI-Apex:latest',True),
                            ('bugtraceai-apex-hermes:latest',True),('claude:reconcile-notes',False),('aws:ec2-tools',False)]:
            self.assertEqual(hidden,registry.protected(self.cfg,text),text)
    def test_codex_fallback_path(self):
        from omega import discovery
        with patch('omega.discovery.shutil.which',return_value=None),patch('omega.discovery.Path.is_file',return_value=True):
            self.assertTrue(discovery.executable('codex').endswith('codex.exe'))
        with patch('omega.discovery.shutil.which',return_value=None),patch('omega.discovery.Path.is_file',return_value=False):
            self.assertIsNone(discovery.executable('codex'))
