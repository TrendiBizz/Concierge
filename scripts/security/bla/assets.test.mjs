import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

function run(name, globals) {
  const file = new URL('../../../api/static/' + name + '.min.js', import.meta.url);
  runInNewContext(readFileSync(file, 'utf8'), globals, {
    contextCodeGeneration: { strings: false, wasm: false },
  });
}

function script(name) {
  return {
    src: 'https://example.test/' + name + '.js',
    getAttribute: key => key === 'data-key' ? 'a+b' : null,
  };
}

test('chat loads config once and preserves its public language settings', () => {
  const calls = [];
  const globals = {
    URL, URLSearchParams, crypto, window: {}, location: { href: 'https://client.test/' },
    document: { currentScript: script('widget') },
    fetch: url => { calls.push(url); return new Promise(() => {}); },
  };
  run('widget', globals);
  run('widget', globals);
  assert.deepEqual(calls, ['https://example.test/api/v1/widget-config?key=a%2Bb']);
  assert.equal(globals.window.__ccWidgetI18n.lang, 'en');
});

test('reviews render body text from the public endpoint', async () => {
  const currentScript = script('reviews-widget');
  let root, endpoint;
  currentScript.parentNode = { insertBefore: node => { root = node; } };
  run('reviews-widget', {
    document: {
      currentScript,
      createElement: () => ({ style: {}, children: [], appendChild(n) { this.children.push(n); } }),
    },
    fetch: async url => {
      endpoint = url;
      return { json: () => ({ reviews: [{ rating: 5, author: 'Ann', body: 'Great' }] }) };
    },
  });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(endpoint, 'https://example.test/api/v1/reviews?key=a%2Bb');
  assert.equal(root.children[0].children[1].textContent, 'Great');
});

test('owner push still targets the workspace', () => {
  const handlers = {};
  let alert;
  run('owner-sw', { self: {
    addEventListener: (event, fn) => { handlers[event] = fn; },
    registration: { showNotification: (title, options) => { alert = options; } },
  } });
  handlers.push({ waitUntil() {} });
  assert.equal(alert.data.url, '/owner-ui');
  assert.equal(typeof handlers.notificationclick, 'function');
});
