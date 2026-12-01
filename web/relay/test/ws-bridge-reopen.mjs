// Reopen the bridged socket several times to prove slots are released, then hold
// two at once to check the second concurrent bridge.
import { createHmac } from 'node:crypto';
import fs from 'node:fs';
import WebSocket from 'ws';

const s = JSON.parse(fs.readFileSync('D:/EEworld/private/relay-secrets.json', 'utf8'));
const cookie = 'nrelay_auth=' + createHmac('sha256', s.access_key).update('nano-relay-session-v1').digest('hex');

function open(label, holdMs) {
  return new Promise((resolve) => {
    const ws = new WebSocket('wss://relay.accsci.top/ws/webim', { headers: { Cookie: cookie } });
    const events = [];
    let settled = false;
    const done = (result) => {
      if (settled) return;
      settled = true;
      try { ws.close(); } catch { /* ignore */ }
      console.log(`${label}: ${result} [${events.join(',')}]`);
      resolve(result);
    };
    ws.on('open', () => events.push('open'));
    ws.on('message', (d) => events.push(`msg:${d.toString().slice(0, 60)}`));
    ws.on('close', (code, reason) => done(events.includes('open') ? `ok ${code}` : `fail ${code} ${reason}`));
    ws.on('error', (e) => events.push(`err:${e.message}`));
    setTimeout(() => done(events.includes('open') ? 'ok held' : 'fail silent'), holdMs);
  });
}

for (let i = 1; i <= 3; i += 1) {
  await open(`seq#${i}`, 3000);
  await new Promise((r) => setTimeout(r, 1200));
}
console.log('[test] two concurrent bridges');
await Promise.all([open('pair#1', 4000), open('pair#2', 4000)]);
process.exit(0);
