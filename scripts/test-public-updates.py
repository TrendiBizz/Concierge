import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name in ['api/app/data/addons.json','docs/offer-guide.json','docs/public-updates.json','website/concierge.html','website/seo.html']:
        (root/name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(name, root/name)
    def run(*args):
        return subprocess.run([sys.executable,Path('scripts/offer-guide.py').resolve(),*args],cwd=root,capture_output=True,text=True)
    path = root/'docs/public-updates.json'
    news = json.loads(path.read_text())
    news['concierge']['2026-11'] = [['Older <example>', 'Test archive']]
    path.write_text(json.dumps(news))
    assert 'Run python3 scripts/offer-guide.py --write' in run().stderr
    run('--write').check_returncode()
    run().check_returncode()
    for product, other in [('concierge','seo'),('seo','concierge')]:
        page = (root/'website'/f'{product}.html').read_text()
        assert page.count('id="whats-new"') == page.count('href="#whats-new"') == 1
        assert news[product]['2026-12'][0][0] in page and news[other]['2026-12'][0][0] not in page
        if product == 'concierge':
            assert page.index('December 2026') < page.index('<details><summary><time datetime="2026-11">November 2026')
            assert 'Older &lt;example&gt;' in page
        else:
            assert 'Test archive' not in page
print('Passed navigation, product isolation, archive order, escaping and stale page checks')
