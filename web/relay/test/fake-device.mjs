/**
 * Fake device for relay smoke tests. Pretends to be the Nano board: connects
 * over WebSocket and answers relayed requests with local JSON.
 *
 *   node fake-device.mjs <relayBaseUrl> <deviceToken> [deviceId]
 */
const [base, token, deviceId = 'nano'] = process.argv.slice(2);
if (!base || !token) {
  console.error('usage: node fake-device.mjs <baseUrl> <deviceToken> [deviceId]');
  process.exit(2);
}

const url = `${base.replace(/^http/, 'ws')}/device/${deviceId}/ws?token=${encodeURIComponent(token)}`;
console.log('connecting', url.replace(token, '<token>'));

const ws = new WebSocket(url);
let seq = 0;

ws.addEventListener('open', () => {
  console.log('open');
  ws.send(JSON.stringify({ type: 'hello', fw: 'fake-device/0.1' }));
});

ws.addEventListener('message', (ev) => {
  let msg;
  try { msg = JSON.parse(ev.data); } catch { return; }
  console.log('recv', JSON.stringify(msg).slice(0, 200));

  if (msg.type === 'req') {
    const body = JSON.stringify({
      fake: true,
      method: msg.method,
      path: msg.path,
      id: msg.id,
      seq: ++seq,
      auth_seen: msg.headers?.authorization ? 'present' : 'absent',
    });
    ws.send(JSON.stringify({
      type: 'res',
      id: msg.id,
      status: 200,
      headers: { 'content-type': 'application/json' },
      body,
    }));
  }
  if (msg.type === 'quota') console.error('quota exhausted', msg);
});

ws.addEventListener('close', (ev) => console.log('close', ev.code, ev.reason));
ws.addEventListener('error', (ev) => console.error('error', ev.message || ev));

setInterval(() => {
  if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'ping' }));
}, 30000);
