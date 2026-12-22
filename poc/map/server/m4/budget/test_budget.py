import multiprocessing
from pathlib import Path
import tempfile
import unittest
from m4.budget import Ledger, BudgetError, TOTAL_BYTES

FLAGS = dict(price_verified=True, permission_verified=True, taxes_verified=True, conversion_verified=True)


def race(path, key, queue):
    ledger = Ledger(path)
    ledger.open_product(key)
    try:
        queue.put(ledger.reserve(key,key,1,1500,**FLAGS))
    except BudgetError:
        queue.put(False)


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name)/'ledger.sqlite')
        self.l = Ledger(self.path)
        self.l.open_product('p')

    def test_process_race(self):
        ctx = multiprocessing.get_context('spawn')
        q = ctx.Queue()
        ps = [ctx.Process(target=race,args=(self.path,str(i),q)) for i in range(4)]
        for p in ps: p.start()
        for p in ps:
            p.join(15)
            self.assertEqual(p.exitcode,0)
        self.assertEqual(sum(q.get(timeout=1) for _ in ps),1)
        self.assertEqual(self.l.headroom()['minor_remaining'],500)

    def test_restart_and_coalescing(self):
        self.assertTrue(self.l.reserve('p','secret-url',50,**FLAGS))
        l = Ledger(self.path)
        self.assertFalse(l.reserve('p','secret-url',50,**FLAGS))
        self.assertEqual(l.headroom()['bytes_remaining'],TOTAL_BYTES-50)
        self.assertNotIn('secret-url',str(l.audit()))
        l.reconcile('secret-url',30,0)
        self.assertEqual(l.headroom()['bytes_remaining'],TOTAL_BYTES-30)

    def test_unknown_and_loss(self):
        with self.assertRaises(BudgetError): self.l.reserve('p','a',1)
        with self.assertRaises(BudgetError): self.l.reserve('p','a',1,currency='CAD',**FLAGS)
        self.l.reserve('p','a',1,**FLAGS)
        with self.assertRaises(BudgetError): self.l.reconcile('a',2,0)
        with self.assertRaises(BudgetError): self.l.reserve('p','b',1,**FLAGS)
        self.assertEqual(self.l.audit()[-1]['kind'],'loss')

    def test_smaller_cap_no_reset(self):
        self.l.open_product('small',attempts=1,bytes_limit=2)
        self.l.reserve('small','a',2,**FLAGS)
        self.l.open_product('small')
        with self.assertRaises(BudgetError): self.l.reserve('small','b',1,**FLAGS)
        self.l.reject_response('a')
        self.assertTrue(Ledger(self.path).headroom()['stopped'])

    def test_aggregate(self):
        for i in range(8):
            self.l.open_product(str(i))
            self.l.reserve(str(i),str(i),256*1024**2,**FLAGS)
        with self.assertRaises(BudgetError): self.l.reserve('p','extra',1,**FLAGS)

    def test_stale_and_malformed(self):
        with self.l.transaction() as db: db.execute('UPDATE products SET deadline=0')
        with self.assertRaises(BudgetError): self.l.reserve('p','a',1,**FLAGS)
        with self.assertRaises(BudgetError): self.l.open_product('bad',seconds=181)
        with self.assertRaises(BudgetError): self.l.reserve('p','a',True,**FLAGS)


if __name__ == '__main__': unittest.main()
