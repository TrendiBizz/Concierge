import unittest,tempfile
from unittest.mock import patch
import expansion as e
import expansion_report as rep

class ExpansionTests(unittest.TestCase):
    def test_month(self):
        month='2026-12'
        history=[]
        def data(p):
            if p.name=='business.json':
                return {'observations':{'reddit':[['Potential buying question',f'https://www.reddit.com/r/test/comments/a{i}/demo/'] for i in range(50)]}}
        with patch.object(e,'read',data),patch.object(e.Path,'read_text',return_value=' '.join('https://youtu.be/'+str(i).zfill(11) for i in range(30))):
            for i in range(62):
                q=e.pending(month,history)
                e.check(month,history,q)
                self.assertLessEqual(len(q),11)
                for kind,name,body in q:
                    history.append(dict(name=name,kind=kind,programme='expansion',month=month,cap=e.ROUTES[kind][1]))
        self.assertEqual(len(history),332)
        self.assertEqual(len({r['name'] for r in history}),332)
        self.assertEqual(sum(r['cap'] for r in history),427500)
    def test_caps(self):
        for cap,programme in [(499999,'expansion'),(2829999,'business')]:
            with self.assertRaises(RuntimeError):e.check('m',[dict(month='m',cap=cap,programme=programme)],[('intent','x',{})])
    def test_floor(self):
        with tempfile.TemporaryDirectory() as t,patch.object(e,'D',e.Path(t)),patch.object(e,'OUT',e.Path(t)),patch.object(e,'pending',return_value=[('intent','a',{})]),patch.object(e,'watch',return_value='hold'),patch.object(e.sp,'check_output',return_value='price: $0.0125/call'),patch.object(e.sp,'run') as call:
            with self.assertRaises(RuntimeError):e.run(True)
            call.assert_not_called()
    def test_themes(self):
        self.assertEqual(rep.themes('After-hours pricing and human backup'),['After hours','Human handoff','Pricing'])
    def test_dropped(self):
        with tempfile.TemporaryDirectory() as t:
            p=e.Path(t)/'dropped.json'
            p.write_text('{"2026-12-extra-links-aircall.io": "429, no replay"}')
            with patch.object(e,'DROPS',p):
                names=[n for _,n,_ in e.pending('2026-12',[])]
                self.assertNotIn('2026-12-extra-links-aircall.io',names)
                self.assertTrue(any(n.startswith('2026-12-extra-links-') for n in names))
    def test_price_drift(self):
        with tempfile.TemporaryDirectory() as t,patch.object(e,'D',e.Path(t)),patch.object(e,'OUT',e.Path(t)),patch.object(e,'pending',return_value=[('video','a',{})]),patch.object(e.sp,'check_output',return_value='price: $1/call'),patch.object(e.sp,'run') as call:
            with self.assertRaises(RuntimeError):e.run(True)
            call.assert_not_called()
