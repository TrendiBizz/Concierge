"""Render approved public summaries and validate the change record for a revision range."""
import argparse, json, subprocess
from pathlib import Path
from html import escape

parser = argparse.ArgumentParser()
parser.add_argument('--write', action='store_true')
parser.add_argument('--base')
args = parser.parse_args()
guide = json.loads(Path('docs/offer-guide.json').read_text())
cats = json.loads(Path('api/app/data/addons.json').read_text())
seen = set()
from datetime import date

def whats_new(product, months):
    if not months:
        raise ValueError('Missing public updates for '+product)
    html = ['<section class="design-section section--surface" id="whats-new"><div class="wrap">',
            '<h2>What’s new</h2>']
    for index, month in enumerate(sorted(months, reverse=True)):
        label = date.fromisoformat(month+'-01').strftime('%B %Y')
        if not months[month]:
            raise ValueError('Empty public update for '+month)
        heading = f'<time datetime="{month}">{label}</time>'
        html.append(f'<details><summary>{heading}</summary>' if index else f'<h3>{heading}</h3>')
        html.append('<ul>')
        for title, body in months[month]:
            if not title.strip() or not body.strip():
                raise ValueError('Missing public copy for '+month)
            html.append(f'<li><strong>{escape(title)}</strong><p>{escape(body)}</p></li>')
        html.append('</ul></details>' if index else '</ul>')
    html.append('<a class="refresh-text-link" href="#add-ons">Compare add-ons ↓</a></div></section>')
    other, label = ('seo', 'SEO') if product == 'concierge' else ('concierge', 'Concierge')
    html.insert(-1, f'<p><a href="/{other}#whats-new">See what’s new in {label}</a></p>')
    return html

news = json.loads(Path('docs/public-updates.json').read_text())
if set(news) != {'concierge','seo'}:
    raise ValueError('Expected Concierge and SEO public updates')
updates = {}
for product in ('concierge','seo'):
    cat = next(c for c in cats if c['catalog_id']==product+'_addons')
    path = Path('website', product+'.html')
    page = path.read_text()
    start, end = '<!-- offer-guide -->', '<!-- /offer-guide -->'
    if start in page:
        page = page[:page.index(start)] + page[page.index(end)+len(end):]
    if page.count('href="#whats-new"') != 1:
        raise SystemExit('Check the What’s new navigation link in '+str(path))
    anchor = '<p class="wrap"><a class="btn" href="/'+product+'/add-ons">'
    if page.count(anchor)!=1:
        raise SystemExit('Missing or duplicate selector link in '+str(path))
    groups = {}
    for item in cat['addons']:
        key = item['id']
        if key in seen or key not in guide:
            raise SystemExit('Duplicate or missing public summary for '+key)
        seen.add(key)
        title, use = guide[key]
        if not title.strip() or not use.strip():
            raise SystemExit('Empty summary for '+key)
        groups.setdefault(item['category'],[]).append(
            f'<li><strong>{escape(title)}</strong> — {escape(use)}</li>')
    included = 'All are included in Concierge at USD $199 a month. ' if product == 'concierge' else ''
    block = [start, *whats_new(product, news[product]),'<section class="design-section" id="add-ons"><div class="wrap">',
             f'<h2>{escape(cat["product_line"])} add-ons</h2>',
             f'<p>Explore {len(cat["addons"])} options by category. {included}Choose the ones you want to discuss on the next page. Availability depends on your setup.</p>']
    for group, rows in groups.items():
        block.extend([f'<details><summary>{escape(group)} ({len(rows)})</summary><ul>',*rows,'</ul></details>'])
    block.extend(['</div></section>',end])
    updates[path] = page.replace(anchor,'\n'.join(block)+anchor)
if seen!=set(guide):
    raise SystemExit('Remove stale summaries')
for path, rendered in updates.items():
    if args.write:
        path.write_text(rendered)
    elif path.read_text()!=rendered:
        raise SystemExit('Run python3 scripts/offer-guide.py --write')
if args.base:
    files = subprocess.check_output(['git','diff','--name-only','--diff-filter=AM',args.base,'HEAD','--','docs/changes/*.json'],text=True).splitlines()
    if not files:
        raise SystemExit('Add a dated JSON change record under docs/changes/')
    for name in files:
        record = json.loads(Path(name).read_text())
        for field in ('change','customer_effect','verification','offer_decision'):
            if not isinstance(record.get(field),str) or not record[field].strip():
                raise SystemExit(name+' missing '+field)
        if not isinstance(record.get('addon_ids'),list) or set(record['addon_ids'])-seen:
            raise SystemExit(name+' invalid addon_ids')
print('Verified',len(seen),'public summaries')
