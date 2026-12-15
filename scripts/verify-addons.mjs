import assert from 'node:assert/strict';
import {readFileSync,existsSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {homedir} from 'node:os';

const root = fileURLToPath(new URL('../', import.meta.url));
const catalogs = JSON.parse(readFileSync(root+'api/app/data/addons.json','utf8'));
assert.equal(catalogs.length,2);
const seen = new Set(), names = new Set();
for (const [kind,total] of Object.entries({concierge:22,seo:15})) {
  const c = catalogs.find(x => x.catalog_id === kind+'_addons');
  assert.equal(c.addons.length,total);
  if (kind === 'concierge') assert.equal(Object.keys(c.business_types).length,15);
  const ids = new Set(c.addons.map(a=>a.id));
  for (const b of Object.values(c.business_types)) {
    const group = [...b.recommended_addons,...b.optional_relevant_addons];
    assert.equal(new Set(group).size,group.length,b.label);
    assert(group.every(id=>ids.has(id)),b.label);
  }
  for (const a of c.addons) {
    const name = a.name.toLowerCase().trim();
    assert(!seen.has(a.id) && !names.has(name),a.id);
    names.add(name);
    seen.add(a.id);
    assert(a.intake_fields.every(f=>f.required));
    assert(a.intake_fields.some(f=>f.type==='checkbox' && f.key==='setup_consent'));
    assert.equal(new Set(a.intake_fields.map(f=>f.key)).size,a.intake_fields.length);
  }
  console.log(kind,total,'unique modules');
}
const python = [process.env.PYTHON,root+'api/.venv/bin/python',root+'.venv/bin/python',
  homedir()+'/work-staging/venv-concierge/bin/python'].find(p=>p && existsSync(p)) || 'python3';
const r = spawnSync(python,['-m','pytest','-q','tests/test_addon_intake.py',
  'tests/test_site_enquiry.py::test_addon_manifest_survives_long_message'],{
  cwd:root+'api',stdio:'inherit',env:{...process.env,PYTHONPATH:root+'QA/verification/shims'}
});
if(r.error) throw r.error;
process.exitCode = r.status ?? 1;
