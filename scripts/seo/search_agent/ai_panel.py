"""One repeatable, English, US buyer question panel. Never count no answer as a brand miss."""
from pilot import call,ThreadPoolExecutor
import sys
questions="""Which AI receptionists work well for small construction businesses?
What is the monthly cost of an AI receptionist for a small business?
Which AI answering services have flat monthly pricing?
Which AI receptionists work for a deaf business owner?
Which AI phone services can handle after hours plumbing enquiries?
Which services combine website chat with business phone answering?
Which AI receptionists can transfer calls to a human?
Which virtual receptionists support booking and follow up?
Which AI receptionists offer a free trial?
Which AI receptionists have local data processing options?
What are good alternatives to Smith AI for trades?
Which AI assistants can qualify quote enquiries?
What is the difference between an AI receptionist and an answering service?
Which services track AI mentions of a small business?
Which SEO services offer weekly reporting?
Which tools check Googlebot access to a website?
How can I check if an AI crawler can read my website?
How can a company earn citations in AI search?
Which tools compare competitor page SEO?
Which tools estimate lost revenue from missed business calls?
Which AI receptionist works for property managers?
Which AI receptionist works for a small electrical contractor?
How can a business measure the ROI of an AI answering service?
Which AI receptionists support real estate viewing requests?
How can I diagnose why my business is missing from Google?""".splitlines()
if __name__=='__main__' and sys.argv[1:]==['authorised-pilot']:
    assert len(questions)==25
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(call,[(f'aimode-{i:02}','dataforseo.x.serp-google-ai-mode-live-advanced',4000,[dict(language_code='en',location_code=2840,keyword=q)]) for i,q in enumerate(questions)]))
