import { readFile, writeFile } from 'node:fs/promises';
import { minify } from 'terser';
import { checkRelease } from './check.mjs';
import { fileURLToPath } from 'node:url';

const root = new URL('../../../api/static/', import.meta.url);
for (const name of ['widget', 'reviews-widget', 'owner-sw']) {
  const source = await readFile(new URL(name + '.js', root), 'utf8');
  const output = fileURLToPath(new URL(name + '.min.js', root));
  // Keep public property names, event names and payload keys stable across clients.
  const { code } = await minify(source, {
    mangle: { properties: false },
    compress: false,
    format: { comments: false },
    sourceMap: false,
  });
  if (!code || code === source.trim()) throw new Error('No transformation for ' + name);
  if (process.argv.includes('--check')) {
    if (await readFile(output, 'utf8') !== code + '\n') {
      throw new Error(name + ' is stale. Run npm --prefix scripts/security/bla run build');
    }
  } else {
    await writeFile(output, code + '\n');
  }
  checkRelease(output);
}
