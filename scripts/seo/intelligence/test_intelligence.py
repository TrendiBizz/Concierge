import unittest, tempfile, json, datetime as dt
from unittest.mock import patch
from pathlib import Path
import wallet,refresh,analyse
class Tests(unittest.TestCase):
    def test_floor(self):
        self.assertEqual(wallet.state(1000000),'low')
        self.assertEqual(wallet.state(999999),'low')
        self.assertEqual(wallet.state(1000001,2),'hold')
        self.assertEqual(wallet.state(1000001,1),'ok')
    def test_notification(self):
        with tempfile.TemporaryDirectory() as d, patch.object(wallet,'R',Path(d)),patch.object(wallet,'balance',side_effect=[999999,999999,2000000,1000000]),patch.object(wallet.subprocess,'run') as notify,patch('builtins.print'):
            notify.return_value.returncode=0
            for i in range(4):wallet.watch()
            self.assertEqual(notify.call_count,2)
            self.assertIn('top up',notify.call_args.args[0][-1])
    def test_cap(self):
        jobs=list(refresh.plan(dt.date(2027,1,4)))
        self.assertEqual(len(set(j[0] for j in jobs)),72)
        self.assertTrue(all(cap==9200 for n,provider,cap,b in jobs if provider.startswith('cloro')))
        self.assertLessEqual(sum(refresh.EST[provider]*(5 if '-local-' in n else 1) for n,provider,cap,b in jobs),800000)
    def test_spent_actual(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d); (f/'a.json').write_text(json.dumps({'receipt':{'_treg':{'charged_micro':1200}}}))
            rows=[{'month':'2026-12','name':'a','cap':9200},{'month':'2026-12','name':'b','cap':9200},{'month':'2026-11','name':'c','cap':9200}]
            self.assertEqual(refresh.spent(f,rows,'2026-12'),1200+9200)
    def test_no_retry(self):
        with tempfile.TemporaryDirectory() as d,patch.object(refresh,'R',Path(d)),patch.object(refresh,'watch',return_value='ok'),patch.object(refresh.sp,'check_output',return_value='price: $1.2/1K successes\nnative_price: 3 credits'),patch.object(refresh.sp,'run') as call:
            call.return_value.returncode=0
            call.return_value.stdout='{"_treg":{"charged_micro":2000}}'
            for i in range(2):refresh.run(dt.date(2026,12,16))
            self.assertEqual(call.call_count,36)
    def test_price_formats(self):
        self.assertEqual(str(refresh.unit_price('$1.2/1K successes')),'0.0012')
        self.assertEqual(str(refresh.unit_price('$0.0012/success')),'0.0012')
        self.assertIsNone(refresh.unit_price('price on request'))
    def test_no_spend(self):
        with tempfile.TemporaryDirectory() as d,patch.object(refresh,'R',Path(d)),patch.object(refresh,'watch',return_value='hold'),patch.object(refresh.sp,'run') as call:
            with self.assertRaises(RuntimeError):refresh.run(dt.date(2027,1,4))
            call.assert_not_called()
    def test_overlap(self):
        row=analyse.trend({'segments':{'1query':[['a',90,5,10]],'0query':[['a',30,0,22]],'0query page':[['a','/1',15,0,22],['a','/2',15,0,22]]}})[0]
        self.assertEqual(len(row[-1]),2)
    def test_miss(self):
        self.assertIsNone(analyse.citations({'tasks':[{'result':None}]}))
    def test_dropped_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'reservations.jsonl').write_text(json.dumps({'month':'2026-12','name':'a'})+'\n'+json.dumps({'month':'2026-12','name':'b'})+'\n')
            (p/'b.json').write_text('{}')
            self.assertEqual(analyse.missing_receipts(p),['a'])
            (p/'dropped.json').write_text(json.dumps({'a':'402 route cap, charge 0; dropped, no replay'}))
            self.assertEqual(analyse.missing_receipts(p),[])
            self.assertEqual(analyse.receipts(p),[p/'b.json'])
if __name__=='__main__':unittest.main()
