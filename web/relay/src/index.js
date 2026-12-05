/**
 * Nano relay: exposes the ESP32 board's own web UI over the internet without
 * any inbound port on the device.
 *
 * Access control (edge, before the board is touched)
 *   - /healthz and the device socket are open to their own token check.
 *   - Everything else requires EITHER a signed session cookie obtained from
 *     POST /login with ACCESS_KEY, OR "Authorization: Bearer OWNER_TOKEN".
 *   - Unauthenticated browsers are redirected to a minimal login page.
 *   - The board's own Basic + CSRF authentication still applies on top.
 *
 * Routes
 *   GET  /healthz                     relay liveness (no auth)
 *   GET  /login                       login form
 *   POST /login                       {key} -> sets session cookie, redirects
 *   POST /logout                      clears the cookie
 *   GET  /device/<id>/ws?token=<t>    device socket (DEVICE_TOKEN)
 *   GET  /__relay/info                relay + quota info (session or owner bearer)
 *   *    everything else              forwarded to the device (default DEFAULT_DEVICE)
 */

import { createAuth, sessionInfo } from './auth.js';
import { loginPage } from './loginpage.js';

const DEFAULT_DAILY_LIMIT = 4000;
/** Bump to move every device to a fresh Durable Object (drops stale sockets). */
const DO_NAMESPACE_VERSION = 'v2';
const PROXY_TIMEOUT_MS = 25000;
const BRIDGE_OPEN_TIMEOUT_MS = 8000;
const MAX_BODY = 512 * 1024;
const COOKIE = 'nrelay_auth';
const COOKIE_MAX_AGE = 60 * 60 * 24 * 30;

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  });
}

function defaultDevice(env) {
  return env.DEFAULT_DEVICE || 'nano';
}

// Base64 in 32 KiB slices: String.fromCharCode.apply on a whole attachment-sized
// buffer blows the argument limit.
function base64FromBytes(bytes) {
  let out = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    out += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(out);
}

function bytesFromBase64(text) {
  const raw = atob(text);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

async function sessionToken(env) {
  const secret = env.ACCESS_KEY || '';
  if (!secret) return '';
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey(
    'raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'],
  );
  const sig = await crypto.subtle.sign('HMAC', key, enc.encode('nano-relay-session-v1'));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function readCookie(request, name) {
  const raw = request.headers.get('Cookie') || '';
  for (const part of raw.split(';')) {
    const i = part.indexOf('=');
    if (i < 0) continue;
    if (part.slice(0, i).trim() === name) return part.slice(i + 1).trim();
  }
  return '';
}

async function authorize(request, env, url) {
  if (request.headers.get('Authorization') === `Bearer ${env.OWNER_TOKEN}`) {
    return { ok: true, email: null, setCookies: [] };
  }

  // better-auth session for the one allow-listed mailbox (with rolling refresh)
  const { email, setCookies } = await sessionInfo(env, request);
  if (email && (!env.ALLOWED_EMAIL || email.toLowerCase() === String(env.ALLOWED_EMAIL).toLowerCase())) {
    return { ok: true, email, setCookies };
  }

  // access-key fallback (with 30-day rolling cookie refresh)
  const expected = await sessionToken(env);
  if (!expected) return { ok: false, email: null, setCookies: [] };
  const got = readCookie(request, COOKIE);
  if (!got || got.length !== expected.length) return { ok: false, email: null, setCookies: [] };
  let diff = 0;
  for (let i = 0; i < got.length; i++) diff |= got.charCodeAt(i) ^ expected.charCodeAt(i);
  if (diff !== 0) return { ok: false, email: null, setCookies: [] };
  const secure = url && url.protocol === 'https:' ? ' Secure;' : '';
  return {
    ok: true,
    email: null,
    setCookies: [`${COOKIE}=${expected}; Path=/; HttpOnly;${secure} SameSite=Lax; Max-Age=${COOKIE_MAX_AGE}`],
  };
}

async function authorized(request, env) {
  return (await authorize(request, env)).ok;
}

function withSetCookies(response, setCookies) {
  if (!setCookies || setCookies.length === 0 || response.status === 101 || response.webSocket) {
    return response;
  }
  const headers = new Headers(response.headers);
  for (const c of setCookies) headers.append('Set-Cookie', c);
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
}

function tooMany() {
  return json(429, { error: 'rate_limited' });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === '/__relay/ce-test') {
      const raw = new Uint8Array([31,139,8,0,0,0,0,0,2,3,75,76,74,6,0,162,68,26,123,3,0,0,0]);
      return new Response(raw, { status: 200, headers: { 'content-type': 'text/plain', 'content-encoding': 'gzip' } });
    }

    if (url.pathname === '/__relay/mailtest') {
      if (!(await authorized(request, env))) return json(401, { error: 'relay_auth_required' });
      const to = url.searchParams.get('to') || '';
      const from = url.searchParams.get('from') || 'nano@accsci.top';
      try {
        const res = await env.EMAIL.send({
          to, from, subject: 'Nano relay mail test',
          text: 'If you can read this, Cloudflare Email Sending works for this zone.',
        });
        return json(200, { ok: true, messageId: res.messageId, from, to });
      } catch (e) {
        return json(502, { ok: false, code: e && e.code, message: String((e && e.message) || e) });
      }
    }
    if (url.pathname === '/healthz') {
      return new Response('ok', { headers: { 'cache-control': 'no-store' } });
    }

    // ---- device socket ----
    const wsMatch = url.pathname.match(/^\/device\/([A-Za-z0-9_-]{1,64})\/ws$/);
    if (wsMatch) {
      if (request.headers.get('Upgrade') !== 'websocket') return json(400, { error: 'expected_websocket' });
      if (url.searchParams.get('token') !== env.DEVICE_TOKEN) return json(401, { error: 'bad_device_token' });
      return env.DEVICE.get(env.DEVICE.idFromName(`${wsMatch[1]}:${DO_NAMESPACE_VERSION}`)).fetch(request);
    }

    // ---- login / logout ----
    if (url.pathname === '/login') {
      if (request.method === 'GET') {
        if (await authorized(request, env)) return Response.redirect(`${url.origin}/`, 302);
        return loginPage();
      }
      if (request.method === 'POST') {
        const form = await request.formData().catch(() => null);
        const key = form ? String(form.get('key') || '') : '';
        if (!env.ACCESS_KEY || key !== env.ACCESS_KEY) {
          await new Promise((r) => setTimeout(r, 400)); // slow down guessing
          return loginPage('访问码不正确');
        }
        const token = await sessionToken(env);
        const secure = url.protocol === 'https:' ? ' Secure;' : '';
        return new Response(null, {
          status: 303,
          headers: {
            Location: '/',
            'Set-Cookie': `${COOKIE}=${token}; Path=/; HttpOnly;${secure} SameSite=Lax; Max-Age=${COOKIE_MAX_AGE}`,
            'cache-control': 'no-store',
          },
        });
      }
      return json(405, { error: 'method_not_allowed' });
    }

    if (url.pathname === '/logout') {
      const cookies = [
        `${COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0`,
        // better-auth session cookie (Secure prefix), cleared by name
        `__Secure-better-auth.session_token=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`,
        `better-auth.session_token=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`,
      ];
      const headers = new Headers({ Location: '/login', 'cache-control': 'no-store' });
      for (const c of cookies) headers.append('Set-Cookie', c);
      return new Response(null, { status: 303, headers });
    }

    // ---- better-auth: email one-time code (public: this IS the login) ----
    if (url.pathname.startsWith('/api/auth/')) {
      const auth = createAuth(env);
      if (!auth) return json(503, { error: 'auth_not_configured' });
      // Only the allow-listed mailbox may ask for a code.
      if (url.pathname.endsWith('/send-verification-otp') && request.method === 'POST') {
        let email = '';
        try {
          const body = await request.clone().json();
          email = body && body.email ? String(body.email).toLowerCase() : '';
        } catch { /* malformed body: let better-auth answer */ }
        if (env.ALLOWED_EMAIL && email && email !== String(env.ALLOWED_EMAIL).toLowerCase()) {
          return json(403, { error: 'email_not_allowed' });
        }
      }
      try {
        return await auth.handler(request);
      } catch (e) {
        return json(500, { error: 'auth_handler_failed', message: String((e && e.stack) || e).slice(0, 900) });
      }
    }

    // ---- everything below needs a session ----
    const authResult = await authorize(request, env, url);
    if (!authResult.ok) {
      const wantsHtml = (request.headers.get('Accept') || '').includes('text/html');
      if (wantsHtml) return Response.redirect(`${url.origin}/login`, 302);
      return json(401, { error: 'relay_auth_required', login: `${url.origin}/login` });
    }

    if (url.pathname === '/__relay/info') {
      const stub = env.DEVICE.get(env.DEVICE.idFromName(`${defaultDevice(env)}:${DO_NAMESPACE_VERSION}`));
      const infoRes = await stub.fetch(new Request(new URL('/info', url), request));
      const data = await infoRes.json().catch(() => null);
      if (data && typeof data === 'object') {
        return withSetCookies(json(infoRes.status, { ...data, email: authResult.email || null }), authResult.setCookies);
      }
      return withSetCookies(infoRes, authResult.setCookies);
    }

    // API calls travel to the board; everything else is the UI itself, served
    // by the Worker. The board's own pages are gzipped in a way Cloudflare
    // cannot relay byte-for-byte, so the public front end lives at the edge.
    if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/ws/')) {
      const res = await env.DEVICE.get(env.DEVICE.idFromName(`${defaultDevice(env)}:${DO_NAMESPACE_VERSION}`)).fetch(request);
      return withSetCookies(res, authResult.setCookies);
    }

    if (env.ASSETS) {
      const assetResponse = await env.ASSETS.fetch(request);
      if (assetResponse.status !== 404) {
        return withSetCookies(assetResponse, authResult.setCookies);
      }
    }
    return json(404, { error: 'not_found' });
  },
};

function logoutBadge(email) {
  if (!email) return '';
  const safe = String(email).replace(/[<>&"]/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' }[c]));
  return `<div id="nrelay-session" style="position:fixed;right:14px;bottom:14px;z-index:2147483000;font:12px/1.4 system-ui,sans-serif;background:#000b;color:#c8ccd2;padding:6px 10px;border-radius:999px;backdrop-filter:blur(6px)">${safe} · <a href="/logout" style="color:#8ab4f8;text-decoration:none">退出</a></div>`;
}

export class DeviceRelay {
  constructor(state, env) {
    this.state = state;
    this.env = env;
    this.pending = new Map();
    this.bridges = new Map();
    this.seq = 0;
    this.msgCount = null;
    this.day = null;
  }

  async fetch(request) {
    const url = new URL(request.url);
    const rest = url.pathname.replace(/^\/device\/[^/]+/, '');
    if (rest === '/ws') return this.acceptSocket();
    if (rest === '/info') return this.info();
    if (rest.startsWith('/ws/') && (request.headers.get('Upgrade') || '').toLowerCase() === 'websocket') {
      return this.bridgeWebSocket(rest);
    }
    return this.proxy(request, rest + url.search);
  }

  acceptSocket() {
    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);
    this.state.acceptWebSocket(server);
    return new Response(null, { status: 101, webSocket: client });
  }

  newestDeviceSocket() {
    const sockets = this.sockets();
    let device = sockets.length ? sockets[sockets.length - 1] : null;
    let newest = -1;
    for (const candidate of sockets) {
      let meta = null;
      try { meta = candidate.deserializeAttachment(); } catch { meta = null; }
      const ts = meta && typeof meta.connected_at === 'number' ? meta.connected_at : -1;
      if (ts > newest) { newest = ts; device = candidate; }
    }
    return device;
  }

  // Browser <-> board WebSocket passthrough: the browser talks to this Durable
  // Object, the board opens its own loopback socket to /ws/*. Frames are relayed
  // as ws_open / ws_tx / ws_rx / ws_close.
  bridgeWebSocket(path) {
    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);
    server.accept();

    const device = this.newestDeviceSocket();
    if (!device) {
      try { server.close(1013, 'device_offline'); } catch { /* ignore */ }
      return new Response(null, { status: 101, webSocket: client });
    }

    const id = `ws-${Date.now().toString(36)}-${++this.seq}`;
    const entry = { id, server, device, opened: false, timer: null };
    entry.timer = setTimeout(() => {
      if (this.bridges.get(id) !== entry) return;
      this.bridges.delete(id);
      try { server.close(1011, 'bridge_open_timeout'); } catch { /* ignore */ }
      try { device.send(JSON.stringify({ type: 'ws_close', id })); } catch { /* ignore */ }
    }, BRIDGE_OPEN_TIMEOUT_MS);
    this.bridges.set(id, entry);

    server.addEventListener('message', (event) => {
      if (this.bridges.get(id) !== entry) return;
      const data = event.data;
      const frame = typeof data === 'string'
        ? { type: 'ws_tx', id, data, binary: false }
        : { type: 'ws_tx', id, data: base64FromBytes(new Uint8Array(data)), binary: true };
      try { device.send(JSON.stringify(frame)); } catch { /* device gone */ }
    });
    server.addEventListener('close', () => {
      if (this.bridges.delete(id)) {
        try { device.send(JSON.stringify({ type: 'ws_close', id })); } catch { /* ignore */ }
      }
    });

    try { device.send(JSON.stringify({
      type: 'ws_open', id, path,
      auth: this.env.OWNER_BASIC ? `Basic ${this.env.OWNER_BASIC}` : '',
    })); } catch { /* ignore */ }
    return new Response(null, { status: 101, webSocket: client });
  }

  deviceBridgeFrame(ws, msg) {
    const entry = this.bridges.get(msg.id);
    if (!entry || entry.device !== ws) return;

    if (msg.type === 'ws_open_ok') {
      if (entry.opened) return;
      entry.opened = true;
      clearTimeout(entry.timer);
      entry.timer = null;
      return;
    }
    if (msg.type === 'ws_open_err') {
      this.bridges.delete(msg.id);
      clearTimeout(entry.timer);
      try { entry.server.close(1011, String(msg.error || 'device_open_failed')); } catch { /* ignore */ }
      return;
    }
    if (msg.type === 'ws_rx') {
      if (!entry.opened) return;
      try {
        if (msg.binary) entry.server.send(bytesFromBase64(String(msg.data || '')));
        else entry.server.send(String(msg.data || ''));
      } catch { /* browser gone */ }
      return;
    }
    if (msg.type === 'ws_close') {
      this.bridges.delete(msg.id);
      clearTimeout(entry.timer);
      try { entry.server.close(1000, 'device_closed'); } catch { /* ignore */ }
    }
  }

  sockets() {
    return this.state.getWebSockets();
  }

  limit() {
    const n = Number(this.env.DAILY_MSG_LIMIT || DEFAULT_DAILY_LIMIT);
    return Number.isFinite(n) && n > 0 ? n : DEFAULT_DAILY_LIMIT;
  }

  async bumpCounter() {
    const day = new Date().toISOString().slice(0, 10);
    if (this.day !== day || this.msgCount === null) {
      this.day = day;
      this.msgCount = (await this.state.storage.get(`q:${day}`)) || 0;
    }
    this.msgCount += 1;
    if (this.msgCount % 16 === 0) await this.state.storage.put(`q:${this.day}`, this.msgCount);
    return this.msgCount;
  }

  async info() {
    const day = new Date().toISOString().slice(0, 10);
    const stored = (await this.state.storage.get(`q:${day}`)) || 0;
    const sockets = this.sockets();
    return json(200, {
      device_online: sockets.length > 0,
      sockets_detail: sockets.map((s) => {
        let meta = null;
        try { meta = s.deserializeAttachment(); } catch { meta = null; }
        return { state: s.readyState, connected_at: meta && meta.connected_at ? meta.connected_at : 0, fw: meta && meta.fw ? meta.fw : "" };
      }),
      sockets: sockets.length,
      pending: this.pending.size,
      quota: { day, used: Math.max(stored, this.msgCount || 0), limit: this.limit() },
    });
  }

  async proxy(request, pathAndQuery) {
    const sockets = this.sockets();
    if (sockets.length === 0) {
      return new Response(
        '<!doctype html><html lang="zh"><meta charset="utf-8"><title>设备离线</title>' +
        '<body style="font:16px system-ui;display:grid;place-items:center;min-height:100vh;margin:0;background:#0f1115;color:#e8eaed">' +
        '<div style="text-align:center"><h1 style="font-size:20px">设备离线</h1>' +
        '<p style="color:#9aa0a6">中继在线，但板子当前没有连接。</p></div></body></html>',
        { status: 503, headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' } },
      );
    }
    // A reconnecting board can briefly hold two sockets. Pick the one whose
    // hello is newest (attachment survives hibernation); fall back to the last.
    let device = sockets[sockets.length - 1];
    let newest = -1;
    for (const candidate of sockets) {
      let meta = null;
      try { meta = candidate.deserializeAttachment(); } catch { meta = null; }
      const ts = meta && typeof meta.connected_at === 'number' ? meta.connected_at : -1;
      if (ts > newest) { newest = ts; device = candidate; }
    }

    const rid = `${Date.now().toString(36)}-${++this.seq}`;
    const headers = {};
    // The relay session already proved this caller is the owner, so present the
    // board's own credentials here: the browser sees one login, not two.
    if (this.env.OWNER_BASIC) headers['Authorization'] = `Basic ${this.env.OWNER_BASIC}`;
    for (const [k, v] of request.headers) {
      const lk = k.toLowerCase();
      if (this.env.OWNER_BASIC && lk === 'authorization') continue;
      if (['host', 'cf-connecting-ip', 'cf-ray', 'cf-ipcountry', 'content-length',
           'x-forwarded-proto', 'x-real-ip', 'cdn-loop', 'cookie',
           // The board rejects a cross-origin request when Origin is present and
           // does not match its own Host. The firmware drives the API over
           // loopback, so Origin/Referer are dropped here; CSRF still applies.
           'origin', 'referer'].includes(lk)) continue;
      headers[k] = v;
    }

    let body = '';
    let bodyB64 = false;
    const method = request.method;
    if (method !== 'GET' && method !== 'HEAD') {
      const buf = new Uint8Array(await request.arrayBuffer());
      const text = new TextDecoder('utf-8', { fatal: false }).decode(buf);
      if (buf.byteLength > 0 && text.includes('\uFFFD')) {
        body = btoa(String.fromCharCode.apply(null, buf));
        bodyB64 = true;
      } else {
        body = text;
      }
    }

    const frame = JSON.stringify({
      type: 'req', id: rid, method, path: pathAndQuery, headers, body, body_b64: bodyB64,
    });

    const reply = new Promise((resolve) => {
      const timer = setTimeout(() => {
        this.pending.delete(rid);
        resolve(null);
      }, PROXY_TIMEOUT_MS);
      this.pending.set(rid, { resolve, timer });
    });

    // The edge may still list a socket from a previous session for a while.
    // Try newest first and fall through to any socket that accepts the frame.
    let sent = false;
    for (const candidate of [device, ...sockets]) {
      try {
        candidate.send(frame);
        sent = true;
        break;
      } catch { /* try the next socket */ }
    }
    if (!sent) {
      const entry = this.pending.get(rid);
      if (entry) clearTimeout(entry.timer);
      this.pending.delete(rid);
      return json(502, { error: 'device_send_failed' });
    }

    const res = await reply;
    if (!res) return json(504, { error: 'device_timeout' });

    const outHeaders = new Headers();
    for (const [k, v] of Object.entries(res.headers || {})) {
      const lk = k.toLowerCase();
      if (['content-length', 'transfer-encoding', 'connection', 'keep-alive'].includes(lk)) continue;
      try { outHeaders.set(k, String(v)); } catch { /* ignore */ }
    }
    if (!outHeaders.has('cache-control')) outHeaders.set('cache-control', 'no-store');

    let payload = res.body || '';
    let bytes;
    if (res.body_b64) {
      bytes = Uint8Array.from(atob(payload), (c) => c.charCodeAt(0));
    } else {
      if (payload.length > MAX_BODY) return json(502, { error: 'response_too_large', bytes: payload.length });
      bytes = new TextEncoder().encode(payload);
    }

    // The board gzips its UI. A Worker-set Content-Encoding does not reliably
    // reach the browser (and the raw bytes then render as mojibake), so
    // decompress here and always hand the client plain bytes.
    if (bytes.length > 2 && bytes[0] === 0x1f && bytes[1] === 0x8b) {
      try {
        const ds = new DecompressionStream('gzip');
        const writer = ds.writable.getWriter();
        writer.write(bytes);
        writer.close();
        bytes = new Uint8Array(await new Response(ds.readable).arrayBuffer());
        outHeaders.delete('Content-Encoding');
        outHeaders.set('x-relay-gzip', 'inflated');
      } catch (e) {
        outHeaders.set('x-relay-gzip-error', String((e && e.message) || e).slice(0, 120));
      }
    }

    return new Response(bytes, { status: res.status || 502, headers: outHeaders });
  }

  async webSocketMessage(ws, message) {
    const used = await this.bumpCounter();
    if (used > this.limit()) {
      try {
        ws.send(JSON.stringify({ type: 'quota', used, limit: this.limit() }));
        ws.close(1013, 'daily_quota_exceeded');
      } catch { /* ignore */ }
      return;
    }

    let msg;
    try { msg = JSON.parse(typeof message === 'string' ? message : ''); } catch { return; }
    if (!msg || typeof msg.type !== 'string') return;

    if (msg.type === 'ws_open_ok' || msg.type === 'ws_open_err' ||
        msg.type === 'ws_rx' || msg.type === 'ws_close') {
      this.deviceBridgeFrame(ws, msg);
      return;
    }

    if (msg.type === 'res' && msg.id) {
      const entry = this.pending.get(msg.id);
      if (entry) {
        this.pending.delete(msg.id);
        clearTimeout(entry.timer);
        entry.resolve(msg);
      }
      return;
    }
    if (msg.type === 'hello') {
      // Only the newest device session stays: an old socket from a previous
      // firmware build would otherwise keep answering requests. The hello time
      // is persisted on the socket itself so the choice survives hibernation.
      const now = Date.now();
      try { ws.serializeAttachment({ connected_at: now, fw: msg.fw || '' }); } catch { /* ignore */ }
      for (const other of this.sockets()) {
        if (other !== ws) {
          try { other.close(1012, 'replaced_by_new_session'); } catch { /* ignore */ }
        }
      }
      ws.send(JSON.stringify({ type: 'ready', ts: now, quota_limit: this.limit() }));
      return;
    }
    if (msg.type === 'ping') {
      ws.send(JSON.stringify({ type: 'pong', ts: Date.now() }));
    }
  }

  async webSocketClose(ws) {
    for (const [rid, entry] of this.pending) {
      clearTimeout(entry.timer);
      entry.resolve(null);
      this.pending.delete(rid);
    }
    for (const [id, entry] of this.bridges) {
      if (entry.device !== ws) continue;
      clearTimeout(entry.timer);
      this.bridges.delete(id);
      try { entry.server.close(1000, 'device_disconnected'); } catch { /* ignore */ }
    }
  }

  webSocketError(ws) {
    this.pending.clear();
    for (const [id, entry] of this.bridges) {
      if (entry.device !== ws) continue;
      clearTimeout(entry.timer);
      this.bridges.delete(id);
      try { entry.server.close(1011, 'device_error'); } catch { /* ignore */ }
    }
  }
}









