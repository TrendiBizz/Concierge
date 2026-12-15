import unittest,tempfile,csv,json
from pathlib import Path
import measure,panel,pilot,depth

class Tests(unittest.TestCase):
    def test_review_rules(self):
        from decisions import evaluate
        self.assertIn('Sparse',evaluate(90,0,0,0,0,None,None))
        self.assertIn('Investigate',evaluate(60,60,90,1,5,32,10))
        self.assertIn('Observe',evaluate(1,120,80,20,0,3,10))
    def test_repeat(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'r.csv'
            for date,n in [('A',1),('B',2),('B',3)]: measure.save(p,dict(date=date,count=n))
            with p.open() as h:self.assertEqual([r['count'] for r in csv.DictReader(h)],['1','3'])
    def test_panel(self):
        self.assertEqual(len(panel.terms),100)
        for path in set(panel.terms.values()):self.assertTrue((measure.ROOT/'website'/(path.strip('/')+'.html')).exists(),path)
    def test_budget(self):
        jobs=[*pilot.jobs(),*depth.jobs()]
        self.assertEqual(len(set(x[0] for x in jobs)),len(jobs))
        self.assertLess(sum(x[2] for x in jobs)+275000+9400,3500000)
    def test_static(self):
        web=measure.ROOT/'website'
        for c in json.loads((web/'search-review.json').read_text())['checks']:
            if 'contains' not in c:continue
            f=web/(c['path'].strip('/') or 'index')
            if not f.is_file():f=f.with_suffix('.html')
            self.assertIn(c['contains'],f.read_text())
if __name__=='__main__':unittest.main()
