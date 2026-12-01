import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

test('original Claw hash routes work offline; APIs, queries and writes are never cached', async () => {
  const handlers = {}, matched = [];
  const context = {
    URL, Request,
    self: { registration: { scope: 'https://console.example/' }, addEventListener: (name, fn) => { handlers[name] = fn; } },
    caches: { open: async () => ({ match: async url => { matched.push(url); return 'cached-ui'; } }) },
    fetch: async () => { throw new Error('Network blocked'); },
  };
  vm.runInNewContext(readFileSync(new URL('../sw.js', import.meta.url), 'utf8'), context);
  for (const fragment of ['', '#status', '#webim', '#ssh', '#basic']) {
    let response;
    handlers.fetch({ request: { method: 'GET', url: 'https://console.example/' + fragment }, respondWith: p => { response = p; } });
    assert.equal(await response, 'cached-ui');
    assert.equal(matched.at(-1), 'https://console.example/');
  }
  for (const path of ['/api/status', '/api/ssh', '/files/secret', '/?password=test', '/sw.js']) {
    handlers.fetch({ request: { method: 'GET', url: 'https://console.example' + path }, respondWith: () => assert.fail('Private/non-allowlisted response intercepted') });
  }
  handlers.fetch({ request: { method: 'POST', url: 'https://console.example/' }, respondWith: () => assert.fail('Write intercepted') });
});
