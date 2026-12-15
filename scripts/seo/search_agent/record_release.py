"""Append a verified production release once. Run only after the public review passes."""
import csv,fcntl,datetime as dt
from pathlib import Path
p=Path.home()/'OpenBot/Shared/trendi-seo/changes.csv'
day=dt.date(2026,12,16)
pages={'/ai-office-cost':'Usage calculator and cost title','/after-hours-answering':'Align commercial after-hours title and H1','/ai-answering-service':'Worked builder handover and links','/why-business-not-showing-on-google':'Align title and lead intent','/seo':'Public review protocol and first touch tracking','/concierge':'Distinguish conversation example and setup','/concierge-start':'Confirmed enquiry attribution','/penetration-testing':'Confirmed enquiry attribution','/privacy':'Disclose first-touch enquiry reporting'}
if __name__=='__main__':
    with p.open('a+',newline='') as h:
        fcntl.flock(h,fcntl.LOCK_EX);h.seek(0)
        done={(r['deploy_id'],r['url']) for r in csv.DictReader(h)}
        for path,change in pages.items():
            url='https://trendibizz.com'+path
            if ('58eb42eb',url) not in done:
                csv.writer(h).writerow([day,url,change,'git f8da8ea2','git 58eb42eb','58eb42eb',day+dt.timedelta(days=14),'2027-01-13..2027-02-10','2027-02-10','live'])
