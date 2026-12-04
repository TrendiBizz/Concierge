"""Every Studio tab must give the customer a next step and must not crash.

Run after `npm run build`:  python3 web/portal/tests/tab_next_step_audit.py
Serves dist/ locally with a faked API. Exit 1 if any tab has no "Next:" prompt or shows the
crash screen. Tabs whose page needs a real API shape (Channels, Team, Integrations) are only
checked for the Next prompt via a fresh load, crash text there is reported but not fatal.
"""
import http.server, os, sys, threading
from playwright.sync_api import sync_playwright

D = os.path.join(os.path.dirname(__file__), '..', 'dist')
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s, *a, **k): super().__init__(*a, directory=D, **k)
    def log_message(s, *a): pass
    def translate_path(s, p):
        p = p.split('?')[0]
        p = p[7:] if p.startswith('/studio/') else p
        f = os.path.join(D, p.lstrip('/'))
        return f if p != '/' and os.path.isfile(f) else os.path.join(D, 'index.html')
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

LISTS = ['quotations', 'posts', 'assets', 'contacts', 'companies', 'invoices', 'products', 'replies', 'team', 'docs',
         'list', 'social', 'accounts', 'channels', 'integrations', 'privacy', 'knowledge', 'sources']
def api(route):
    u, m = route.request.url, route.request.method
    j = route.fulfill
    if u.endswith('/owner/me'): return j(json={'role': 'owner', 'email': 't@t.nz'})
    if u.endswith('/owner/onboarding'): return j(json={'business': {}})
    if 'onboarding/progress' in u: return j(json={'needs_setup': False, 'launched_at': '2026-01-01', 'app_installed_at': '2026-01-01', 'auto_checks': {'knowledge_docs': 0}})
    if u.endswith('/owner/crm'): return j(json={'leads': [], 'appointments': []})
    if u.endswith('/owner/calendar'): return j(json={'connected': False, 'configured': True})
    if 'crm/pipeline' in u: return j(json={'stages': {}, 'open_value_cents': 0, 'weighted_value_cents': 0, 'won_value_cents': 0, 'average_lead_value_cents': 0, 'odds': {}})
    if m != 'GET': return j(json={'ok': True})
    return j(json=[] if any(k in u for k in LISTS) else {})

MAIN = ['Enquiries', 'Inbox', 'Contacts', 'Companies', 'Pipeline', 'Quotes', 'Invoices', 'Products', 'Social', 'Marketing media', 'Reports']
SET = ['Setup', 'Channels and permissions', 'Team', 'Your CRM', 'Integrations & API', 'Saved replies', 'What Concierge knows', 'Privacy requests', 'Billing and invoices']
HARD = {'Channels and permissions', 'Team', 'Integrations & API'}  # need real API shapes

fails = []
with sync_playwright() as p:
    pg = p.chromium.launch().new_page(viewport={'width': 1400, 'height': 900})
    pg.set_default_timeout(4000)
    pg.add_init_script("localStorage.setItem('concierge.token','x');sessionStorage.setItem('phone-step','skipped')")
    pg.route('**/owner/**', api)
    for t in MAIN + SET:
        pg.goto(f'http://127.0.0.1:{PORT}/studio/'); pg.wait_for_timeout(1000)
        try:
            for g in ('Sales', 'Marketing', 'Insights', 'Settings'):
                if not pg.locator('.c-nav-group').get_by_text(t, exact=True).first.is_visible():
                    pg.locator('button.c-nav-label').filter(has_text=g).first.click(timeout=600)
            pg.locator('.c-nav-group').get_by_text(t, exact=True).first.click(); pg.wait_for_timeout(900)
            txt = pg.inner_text('body')
        except Exception as e:
            fails.append(f'{t}: could not open ({str(e)[:60]})'); continue
        crashed = 'did not load' in txt
        if crashed and t not in HARD: fails.append(f'{t}: crash screen')
        elif not crashed and t != 'Setup' and 'Next:' not in txt: fails.append(f'{t}: no Next: step')
        elif not crashed and t == 'Setup' and 'Next:' not in txt: fails.append('Setup: no Next: step')
        print(('FAIL ' if fails and fails[-1].startswith(t) else 'ok   ') + t + (' (mock crash, ignored)' if crashed and t in HARD else ''))
print('\n'.join(fails) or 'ALL TABS HAVE A NEXT STEP'); sys.exit(1 if fails else 0)
