"""Local Hermes alert. No payment method or top-up command."""
import json, os, subprocess, fcntl, datetime, sys
from pathlib import Path
H=Path.home()
R=H/'OpenBot/Shared/trendi-seo/review'
TREG=H/'.local/bin/treg'
FLOOR=1000000
def balance():
    b=json.loads(subprocess.check_output([TREG,'--json','balance'],timeout=35,stderr=subprocess.DEVNULL))
    if b.get('org_id')!=169323 or type(b.get('balance_micro'))!=int:raise ValueError('wallet')
    return b['balance_micro']
def state(value,cap=0):
    if value<=FLOOR:return 'low'
    if value-cap<FLOOR:return 'hold'
    return 'ok'
def watch(cap=0):
    os.umask(0o077)
    with (R/'wallet.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        p=R/'wallet.json'
        old=json.loads(p.read_text()) if p.exists() else {}
        value=balance()
        s=state(value,cap)
        now=datetime.datetime.now().astimezone()
        asked=old.get('asked') if s=='low' else None
        if s=='low' and asked!=str(now.date()):
            msg=f'Jo, Treg has US${value/1e6:.2f} remaining. Would you like to top up? Paid research is paused. No automatic refill.'
            print(msg,flush=True)
            n=subprocess.run(['/usr/bin/osascript','-e','on run argv','-e','display notification (item 1 of argv) with title "Trendi SEO – top-up request"','-e','end run',msg],capture_output=True,timeout=12)
            if n.returncode==0:asked=str(now.date())
        tmp=p.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(balance_micro=value,checked=now.isoformat(),status=s,asked=asked),indent=2))
        tmp.replace(p)
        return s
if __name__=='__main__':
    try:watch()
    except Exception as exc:
        print('Treg balance unavailable. Check CLI credentials and network. Paid research must wait.',type(exc).__name__)
        sys.exit(1)
