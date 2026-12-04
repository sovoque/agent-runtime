import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from gate import Gate

class GateTests(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.calls=[]
        self.g=Gate(Path(self.dir.name)/'ledger.db',{'write':self.write,'fail':self.fail})

    def write(self,payload,job):
        self.calls.append(job)
        return payload

    def fail(self,payload,job):
        raise ValueError('sensitive error should not be logged')

    def test_requires_approval(self):
        j=self.g.propose('write',{'n':1},'a')
        with self.assertRaises(RuntimeError): self.g.execute(j)
        self.assertEqual(self.calls,[])

    def test_rejected(self):
        j=self.g.propose('write',{},'b')
        self.g.decide(j,False,'reviewer')
        with self.assertRaises(RuntimeError): self.g.execute(j)
        with self.assertRaises(RuntimeError): self.g.decide(j,True,'reviewer')

    def test_unknown_tool(self):
        with self.assertRaises(ValueError): self.g.propose('shell',{},'c')

    def test_idempotent_proposal(self):
        self.assertEqual(self.g.propose('write',{'a':1,'b':2},'d'),
                         self.g.propose('write',{'b':2,'a':1},'d'))
        self.assertNotEqual(self.g.propose('write',{},'d'),self.g.propose('write',{},'e'))

    def test_concurrent_claim(self):
        j=self.g.propose('write',{},'f')
        self.g.decide(j,True,'reviewer')
        def run():
            try: return self.g.execute(j)['state']
            except RuntimeError: return 'denied'
        with ThreadPoolExecutor(max_workers=2) as pool:
            result=list(pool.map(lambda _:run(),range(2)))
        self.assertCountEqual(result,['completed','denied'])
        self.assertEqual(self.calls,[j])
        self.assertEqual([x['state'] for x in self.g.inspect(j)['events']],['pending','approved','running','completed'])

    def test_failure_is_not_retried(self):
        j=self.g.propose('fail',{},'g')
        self.g.decide(j,True,'reviewer')
        self.assertEqual(self.g.execute(j),{'state':'failed','result':{'error_type':'ValueError'}})
        with self.assertRaises(RuntimeError): self.g.execute(j)

    def test_restart_preserves_approval(self):
        j=self.g.propose('write',{'n':1},'h')
        self.g.decide(j,True,'reviewer')
        fresh=Gate(Path(self.dir.name)/'ledger.db',{'write':self.write})
        self.assertEqual(fresh.execute(j)['result'],{'n':1})
