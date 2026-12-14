from tests import Case
from omega import tasks,database,events

class Journal(Case):
    def test_c05_atomic_rollback(self):
        t=self.create()
        with self.assertRaises(ArithmeticError), database.tx(self.db):
            tasks.change(self.db,t,'PAUSED')
            raise ArithmeticError()
        self.assertEqual(3,self.sql('select count(*) from events'))
        self.assertEqual('QUEUED',tasks.get(self.db,t)['status'])
    def test_sequences(self):
        t=self.create()
        self.dispatch(t)
        n=tasks.get(self.db,t)['revision']
        self.assertEqual(list(range(1,n+1)),[x[0] for x in self.db.execute('select sequence from events where task_id=? order by sequence',(t,))])
    def test_no_event_outside_transaction(self):
        with self.assertRaises(RuntimeError):events.emit(self.db,None,'unsafe')
