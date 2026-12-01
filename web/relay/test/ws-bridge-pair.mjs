import { createHmac } from 'node:crypto';
import fs from 'node:fs';
import WebSocket from 'ws';

const s = JSON.parse(fs.readFileSync('D:/EEworld/private/relay-secrets.json', 'utf8'));
const cookie = 'nrelay_auth=' + createHmac('sha256', s.access_key).update('nano-relay-session-v1').digest('hex');

const results = await Promise.all([1, 2].map((n) => new Promise((resolve) => {
  const ws = new WebSocket('wss://relay.accsci.top/ws/webim', { headers: { Cookie: cookie } });
  let openedAt = 0;
  ws.on('open', () => { openedAt = Date.now(); });
  ws.on('message', (d) => console.log(`#${n} msg ${d.toString().slice(0, 80)}`));
  ws.on('close', (code, reason) => {
    resolve(`#${n} closed ${code} reason="${reason.toString()}" after ${openedAt ? Date.now() - openedAt : 0}ms`);
  });
  ws.on('error', (e) => console.log(`#${n} err ${e.message}`));
  setTimeout(() => { try { ws.close(); } catch { /* ignore */ } }, 5000);
})));
console.log(results.join('\n'));
process.exit(0);
