import unittest,datetime as dt,tempfile,json
from unittest.mock import patch,Mock
from pathlib import Path
import business as b, business_report as report, journey
class Tests(unittest.TestCase):
    def test_intent(self):
        self.assertFalse(report.buying_question('Which direction after passing Salesforce admin?'))
        self.assertTrue(report.buying_question('How are you handling missed calls on a job site?'))
        self.assertFalse(report.buying_question('Looking for a LinkedIn network of AI receptionists'))
    def test_month(self):
        jobs={}
        for d in range(1,32):
            for date,k,label,data in b.plan(dt.date(2027,3,d)):
                jobs[date,k,label]=b.quotes[k][1]
        for channel in ('linkedinads','tiktokads'):
            self.assertEqual(sum(k==channel for t,k,l in jobs),3)
        self.assertLess(sum(jobs.values()),b.CAP)
        self.assertFalse(any(k in ('maps','grid') or label=='retellai.com' for t,k,label in jobs))
    def test_sitemap(self):
        self.assertEqual(report.retell_urls(b'<urlset><url><loc>https://www.retellai.com/pricing</loc></url><url><loc>https://example.com/</loc></url></urlset>'),['https://www.retellai.com/pricing'])
        with self.assertRaises(ValueError):report.retell_urls(b'<urlset/>')
    def test_properties(self):
        import property_reports as pr
        with tempfile.TemporaryDirectory() as tmp:
            client=Mock()
            client.get.return_value.json.return_value={'siteEntry':[dict(siteUrl='sc-domain:a.test',permissionLevel='siteRestrictedUser')]}
            client.post.return_value.json.return_value={'rows':[]}
            with self.assertRaises(RuntimeError):
                pr.collect(client,['sc-domain:a.test','sc-domain:b.test'],dt.date.today(),Path(tmp))
            self.assertEqual(client.post.call_count,2)
            self.assertTrue((Path(tmp)/'a.test/latest.json').exists())
            self.assertFalse((Path(tmp)/'b.test/latest.json').exists())
            client.get.return_value.json.return_value={}
            with self.assertRaises(RuntimeError):pr.collect(client,['sc-domain:a.test'],dt.date.today(),Path(tmp))
            self.assertFalse((Path(tmp)/'a.test/latest.json').exists())
    def test_hold(self):
        with tempfile.TemporaryDirectory() as d,patch.object(b,'D',Path(d)),patch.object(b,'watch',return_value='low'),patch.object(b.sp,'run') as call:
            with self.assertRaises(RuntimeError):b.run(dt.date.today())
            call.assert_not_called()
    def test_answer(self):
        self.assertEqual(report.ai_result({'text':'See https://trendibizz.com','sources':[{'url':'https://trendibizz.com/seo'}]})[:2],[False,True])
        self.assertEqual(report.ai_result({'text':'Trendi'})[:2],[True,None])
        with self.assertRaises(ValueError):report.ai_result({'text':''})
    def test_stream(self):
        for name,origin,expected in [('G-RF9KSYC84Y','https://trendibizz.com',('properties/1','321')),('G-WRONG','https://trendibizz.com',None),('G-RF9KSYC84Y','https://example.org',None)]:
            client=Mock()
            client.get.return_value.json.side_effect=[dict(accountSummaries=[dict(propertySummaries=[dict(property='properties/1')])]),dict(dataStreams=[dict(name='properties/1/dataStreams/321',webStreamData=dict(measurementId=name,defaultUri=origin))])]
            self.assertEqual(journey.discover(client),expected)
    def test_missing_trend(self):
        self.assertEqual(list(report.trend_rows(dict(data=[],keywords=['test']),dt.date.today())),[])
    def test_price_formats(self):
        for s,v in [('$0.00099/call','0.00099'),('$0.99/1K calls','0.00099'),('$1.2/1K calls','0.0012'),('$0.9/1K successes','0.0009'),('$0.011/success','0.011')]:
            self.assertEqual(b.unit_price(s),b.Decimal(v))
        self.assertIsNone(b.unit_price('$0.99/1K'))
        self.assertIsNone(b.unit_price('free'))
    def test_quotes_parse(self):
        for kind,(provider,cap,price) in b.quotes.items():
            self.assertIsNotNone(b.unit_price(price),kind)
    def test_price_gate(self):
        day=dt.date(2027,1,4)
        raw=json.dumps({'_treg':dict(charged_micro=990,http_status=200),'result':{'ok':1}})
        for line,ok in [('price: $0.99/1K calls',True),('price: $0.00099/call',True),('price: $2.00/1K calls',False)]:
            with tempfile.TemporaryDirectory() as d,patch.object(b,'D',Path(d)),patch.object(b,'watch',return_value='ok'),patch.object(b,'plan',return_value=[('2027-W01','autocomplete','0',{})]),patch.object(b.sp,'check_output',return_value='name: x\n'+line),patch.object(b.sp,'run',return_value=Mock(returncode=0,stdout=raw)) as call:
                if ok:
                    b.run(day)
                    self.assertEqual(call.call_count,1)
                    self.assertEqual(json.loads((Path(d)/'2027-W01-autocomplete-0.json').read_text())['charge'],990)
                else:
                    with self.assertRaises(SystemExit):b.run(day)
                    call.assert_not_called()
if __name__=='__main__':unittest.main()
