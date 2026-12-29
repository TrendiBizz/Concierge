import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { checkRelease } from './check.mjs';

test('rejects empty scans, exposed source and unresolved references without changing assets', t => {
  const dir = mkdtempSync(join(tmpdir(), 'concierge-bla-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  assert.throws(() => checkRelease(dir), /"filesInspected":0/);

  const js = join(dir, 'app.js');
  const original = 'void 0;\n';
  writeFileSync(js, original);
  assert.equal(checkRelease(dir), 1);
  const map = join(dir, 'app.js.map');
  const content = JSON.stringify({
    version: 3, sources: ['app.ts'], sourcesContent: ['private fixture'], names: [], mappings: '',
  });
  writeFileSync(map, content);
  assert.throws(() => checkRelease(dir), /embedded-source-text/);
  assert.equal(readFileSync(js, 'utf8'), original);
  assert.equal(readFileSync(map, 'utf8'), content);

  rmSync(map);
  writeFileSync(js, original + '//# sourceMappingURL=app.js.map\n');
  assert.throws(() => checkRelease(dir), /unverified-map-reference/);
});
