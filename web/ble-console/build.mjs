// Original Claw UI is the sole frontend. Package identical assets for both hosts.
import { readFile, mkdir, writeFile, readdir, unlink } from 'node:fs/promises';
import { gzipSync } from 'node:zlib';
import { createHash } from 'node:crypto';
const root = new URL('./', import.meta.url), dist = new URL('dist/', root);
const frontend = new URL('../../firmware/esp-claw/application/edge_agent/components/http_server/frontend_source/', root);
const files = ['index.html', 'favicon.ico', 'manifest.webmanifest', 'icon.svg', 'sw.js', 'marked.umd.min.js', 'purify.min.js'];
const types = ['text/html; charset=utf-8', 'image/x-icon', 'application/manifest+json', 'image/svg+xml', 'text/javascript; charset=utf-8', 'text/javascript; charset=utf-8', 'text/javascript; charset=utf-8'];
await mkdir(dist, { recursive: true });
// Remove only known obsolete generated mini-console files, never source/private data.
const obsolete = ['app.js', 'transport.js', 'protocol.js', 'key-store.js', 'style.css'];
for (const name of await readdir(dist)) {
  if (obsolete.includes(name)) await unlink(new URL(name, dist));
  else if (![...files, '_headers'].includes(name)) throw new Error(`Unexpected deployment file: ${name}`);
}
const assets = new Map();
assets.set('index.html', await readFile(new URL('dist/index.html', frontend)));
assets.set('favicon.ico', await readFile(new URL('public/favicon.ico', frontend)));
for (const name of ['manifest.webmanifest', 'icon.svg']) assets.set(name, await readFile(new URL(name, root)));
const vendors = [
  ['marked.umd.min.js', 'https://esp-claw.com/clientjs/marked@18.0.4/marked.umd.min.js', 'QIom/Ao3tGhg4C4VY5VTDrHMTPzgsih5cGuY30rd/xp6hWQ+xIGIZ4kxhaQQY+PB'],
  ['purify.min.js', 'https://esp-claw.com/clientjs/dompurify@3.4.5/purify.min.js', '7FXQySTrDscwsLx1i8RIqZM/JHoUVstx4CuL2b7tziI4Glhp3/3dm/j3qUTheVXE'],
];
for (const [name, url, integrity] of vendors) {
  let bytes;
  try { bytes = await readFile(new URL(name, dist)); } catch { /* first build */ }
  if (!bytes || createHash('sha384').update(bytes).digest('base64') !== integrity) {
    const response = await fetch(url, { signal: AbortSignal.timeout(30000) });
    if (!response.ok) throw new Error(`Vendor download failed: ${name}`);
    bytes = Buffer.from(await response.arrayBuffer());
    if (createHash('sha384').update(bytes).digest('base64') !== integrity) throw new Error(`Vendor integrity mismatch: ${name}`);
  }
  assets.set(name, bytes);
}
const version = createHash('sha256');
for (const bytes of assets.values()) version.update(bytes);
const sw = await readFile(new URL('sw.js', root), 'utf8');
version.update(sw);
assets.set('sw.js', Buffer.from(sw.replace('__BUILD__', version.digest('hex').slice(0, 16))));
let generated = '/* Generated from original Claw UI by web/ble-console/build.mjs. */\n';
const hashes = {};
for (const [i, name] of files.entries()) {
  const bytes = assets.get(name);
  await writeFile(new URL(name, dist), bytes);
  hashes[name] = createHash('sha256').update(bytes).digest('hex');
  // index/favicon already embedded by the original HTTP component; no duplicate.
  if (i < 2) continue;
  const packed = gzipSync(bytes, { level: 9 });
  generated += `static const unsigned char ble_asset_${i}[]={\n`;
  for (let j = 0; j < packed.length; j += 24) generated += [...packed.subarray(j, j + 24)].join(',') + ',\n';
  generated += '};\n';
}
generated += 'static const struct { const char *name; const char *type; const unsigned char *data; size_t size; } ble_assets[]={\n';
files.forEach((name, i) => { if (i >= 2) generated += `{"${name}","${types[i]}",ble_asset_${i},sizeof(ble_asset_${i})},\n`; });
generated += '};\n';
await writeFile(new URL('../ble_console_assets.inc', frontend), generated);
const html = assets.get('index.html').toString('utf8');
const scripts = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)].map(m => `'sha256-${createHash('sha256').update(m[1]).digest('base64')}'`).join(' ');
const headers = (await readFile(new URL('_headers', root), 'utf8')).replace('__SCRIPT_HASHES__', scripts);
await writeFile(new URL('_headers', dist), headers);
console.log('Packaged original Claw UI for board and Cloudflare:', JSON.stringify(hashes, null, 2));
