import { fileURLToPath } from 'node:url';
import { checkRelease } from './check.mjs';

for (const target of ['api/static', 'website']) {
  const directory = fileURLToPath(new URL('../../../' + target, import.meta.url));
  try {
    console.log(`BLA checked ${checkRelease(directory)} files in ${target}`);
  } catch (error) {
    console.error(`BLA failed for ${target}: ${error.message}`);
    process.exitCode = 1;
  }
}
