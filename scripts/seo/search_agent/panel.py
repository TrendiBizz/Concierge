"""Generate the fixed, auditable international keyword and buyer-question panels."""
import json
from pathlib import Path
terms={}
def add(url,words):
    for word in words.split('|'):
        terms[word]='/'+url
add('concierge','ai receptionist|ai receptionist for small business|virtual ai receptionist|ai receptionist free trial|ai office assistant|ai front desk|ai receptionist for deaf business owners|automated business receptionist')
add('ai-answering-service','ai answering service|ai phone answering service|ai phone answering service for small business|business phone answering service|automated telephone answering service')
add('after-hours-answering','after hours answering service|after hours call answering|after hours appointment booking|weekend call answering|after hours answering service cost')
add('ai-office-cost','ai receptionist cost|ai receptionist pricing|how much does an ai receptionist cost|ai receptionist cost per month|virtual receptionist pricing|ai phone answering service pricing')
add('ai-receptionist-vs-answering-service','ai receptionist vs answering service|ai vs human receptionist')
add('pricing','trendi pricing|trendi concierge price')
add('tools/missed-call-cost-calculator','missed call revenue calculator|missed call cost calculator')
add('tools/ai-receptionist-roi-calculator','ai receptionist roi calculator|virtual receptionist roi')
for name,path in [('builders','ai-office-builders'),('real estate','ai-office-real-estate'),('clinics','ai-office-clinics')]+[(n.replace('-',' '),'ai-receptionist-for-'+n) for n in 'dentists plumbers electricians mechanics accountants property-managers'.split()]:
    add(path,'ai receptionist for '+name+'|answering service for '+name)
add('concierge/add-ons','private ai receptionist|local ai assistant for business|small business kpi dashboard|automated quote enquiries|automated invoice reminders|call quality monitoring|shared business inbox|customer reactivation automation|business document search|staff handbook assistant|ai receptionist for law firms|ai receptionist for business brokers')
add('seo','seo services|small business seo services|ai search optimisation|ai search optimization|google business profile audit|seo audit for business|website conversion audit|seo impressions no clicks|website traffic no enquiries')
add('ai-seo-services','ai seo services|ai seo agency|ai seo consultant|ai seo company')
add('ai-visibility','ai visibility audit|ai visibility tracker|ai brand visibility|ai search visibility checker')
add('generative-engine-optimization','generative engine optimization|answer engine optimization|answer engine optimization vs generative engine optimization|aeo vs geo')
add('get-mentioned-chatgpt-perplexity','how to appear in chatgpt|how to get mentioned in perplexity|chatgpt citations')
add('tools/robots-ai-check','robots.txt checker|google robots check|ai crawler checker|gptbot checker|googlebot robots txt tester')
add('robots-txt-ai-search','googlebot robots txt|robots txt for ai search')
add('tools/site-check','free website audit|website seo checker')
add('tools/structured-data-check','structured data checker|schema markup checker')
add('tools/competitor-comparison','competitor page comparison')
add('why-business-not-showing-on-google','why is my business not showing up on google')
add('indexing-time','how long does google take to index a website')
assert len(terms)==100,len(terms)
if __name__=='__main__':
    print(json.dumps(terms,indent=2))
