import unittest,datetime as dt,tempfile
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
            for date,k,label,data in b.plan(dt.date(2027,3,d),dict(place_id='ChIJexample',lat=-36,lng=174,domain='trendibizz.com')):
                jobs[date,k,label]=b.quotes[k][1]
        for channel in ('linkedinads','tiktokads'):
            self.assertEqual(sum(k==channel for t,k,l in jobs),3)
        self.assertLess(sum(jobs.values()),b.CAP)
        self.assertEqual(sum(k=='grid' for t,k,l in jobs),1)
    def test_unverified(self):
        self.assertFalse(any(k=='grid' for _,k,_,_ in b.plan(dt.date.today())))
        with self.assertRaises(ValueError):list(b.plan(dt.date.today(),dict(place_id='invalid')))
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
if __name__=='__main__':unittest.main()
