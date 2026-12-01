// End-to-end check for the relay's WebSocket passthrough:
//   browser-style wss client -> Worker -> DO bridge -> board /ws/webim
// Sends one chat message through /api/webim/send afterwards, so the assistant
// reply should arrive over the bridged socket.
import { createHmac } from 'node:crypto';
import fs from 'node:fs';
import WebSocket from 'ws';

const BASE = process.env.RELAY_BASE || 'https://relay.accsci.top';
const secrets = JSON.parse(fs.readFileSync('D:/EEworld/private/relay-secrets.json', 'utf8'));
const cookie = `nrelay_auth=${createHmac('sha256', secrets.access_key).update('nano-relay-session-v1').digest('hex')}`;
const chat = process.argv[2] || '用一句话说明你在线。';

const ws = new WebSocket(`${BASE.replace('https:', 'wss:')}/ws/webim`, { headers: { Cookie: cookie } });
let received = 0;

ws.on('open', () => console.log('[test] socket open'));
ws.on('message', (data) => {
  received += 1;
  const text = data.toString();
  console.log(`[test] recv#${received} ${text.slice(0, 220)}`);
});
ws.on('close', (code, reason) => console.log(`[test] closed ${code} ${reason}`));
ws.on('error', (err) => console.log(`[test] error ${err.message}`));

await new Promise((r) => setTimeout(r, 1500));

const csrfRes = await fetch(`${BASE}/api/security/session`, { headers: { Cookie: cookie } });
const csrf = (await csrfRes.json().catch(() => ({}))).csrf_token || '';
console.log(`[test] csrf -> ${csrfRes.status} ${csrf ? `${csrf.slice(0, 8)}…` : '(none)'}`);

const body = { chat_id: `webtest-${Date.now().toString(36)}`, text: chat, files: [] };
const res = await fetch(`${BASE}/api/webim/send`, {
  method: 'POST',
  headers: { Cookie: cookie, 'content-type': 'application/json', 'X-CSRF-Token': csrf },
  body: JSON.stringify(body),
});
console.log(`[test] send -> ${res.status} ${(await res.text()).slice(0, 160)}`);

await new Promise((r) => setTimeout(r, 25000));
console.log(`[test] done, frames=${received}`);
ws.close();
