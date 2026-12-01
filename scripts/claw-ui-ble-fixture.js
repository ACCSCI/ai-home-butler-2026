// Browser-only encrypted GATT fixture. Dummy key 12 repeated 32 times.
// Never deployed. Simulates no real hardware and has no real credentials.
(async () => {
  const salt = new Uint8Array(16).fill(7), encoder = new TextEncoder();
  const owner = await crypto.subtle.importKey('raw', new Uint8Array(32).fill(0x12), 'HKDF', false, ['deriveKey']);
  const derive = direction => crypto.subtle.deriveKey({ name: 'HKDF', hash: 'SHA-256', salt, info: encoder.encode('nano-ble-owner-v1/' + direction) }, owner, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
  const keys = await Promise.all(['request', 'response'].map(derive));
  const state = { ok: true, revision: 1, full_auto: false, hosts: { demo: { host: '192.0.2.1', port: 22, username: 'demo', credential_ref: 'demo', fingerprint: '0'.repeat(64), enabled: true, policy: 'approve', label: '测试主机' } }, credentials: { demo: { type: 'password', references: 1, configured: true, has_passphrase: false } }, pending: { valid: true, host_id: 'demo', request_id: 'fixture-1234', command: 'hostname', expires_seconds: 120 }, job: { state: 'idle', request_id: '' }, audit: [] };
  const calls = []; window.__fixture = { state, calls };
  let input, output, txOffset = 0, seq = 0, chat = '';
  const rpc = body => {
    calls.push(structuredClone(body));
    if (body.op === 'status') return { ok: true, wifi_connected: true, ap_active: false, ip: '192.0.2.2', wifi_mode: 'STA', storage_base_path: '/data' };
    if (body.op === 'wifi-scan') return { ok: true, networks: [{ ssid: 'Fixture-WiFi', rssi: -42, channel: 6, secure: true }] };
    if (body.op === 'wifi-config') return { ok: true, wifi_ssid: 'Fixture-WiFi', wifi_password: '', ap_ssid: 'Nano-Claw', ap_password: '', ap_behavior: 'close_on_sta', time_timezone: 'CST-8' };
    if (body.op === 'chat-send') { seq++; chat = '**测试回复**（模拟板子，不是真实 Agent）'; return { ok: true, queued: true }; }
    if (body.op === 'chat-poll') return { ok: true, seq, text: chat };
    if (body.op === 'ssh') {
      const b = body.body;
      if (b?.op === 'mode') { state.full_auto = b.full_auto; state.revision++; }
      if (b?.op === 'approve' || b?.op === 'reject') state.pending.valid = false;
      return structuredClone(state);
    }
    return { ok: true };
  };
  const device = new EventTarget();
  device.name = 'Fixture Nano (not real hardware)';
  const service = { getCharacteristic: async uuid => ({
    readValue: async () => {
      if (uuid.endsWith('2')) return new DataView(Uint8Array.of(1, ...salt).buffer);
      if (!output) return new DataView(new ArrayBuffer(4));
      const part = output.slice(txOffset, txOffset + 124), frame = new Uint8Array(part.length + 4), view = new DataView(frame.buffer);
      view.setUint16(0, txOffset, true); view.setUint16(2, output.length, true); frame.set(part, 4); txOffset += part.length;
      return view;
    },
    writeValueWithResponse: async frame => {
      const view = new DataView(frame.buffer, frame.byteOffset, frame.byteLength), offset = view.getUint16(0, true), total = view.getUint16(2, true);
      if (!offset) { input = new Uint8Array(total); output = null; }
      input.set(frame.subarray(4), offset);
      if (offset + frame.length - 4 !== total) return;
      const count = input.slice(0, 4), iv = new Uint8Array(12), additionalData = new Uint8Array(20);
      iv.set(count, 8); additionalData.set(salt); additionalData.set(count, 16);
      const params = { name: 'AES-GCM', iv, additionalData, tagLength: 128 };
      const body = JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt(params, keys[0], input.subarray(4))));
      const cipher = new Uint8Array(await crypto.subtle.encrypt(params, keys[1], encoder.encode(JSON.stringify(rpc(body)))));
      output = new Uint8Array(cipher.length + 4); output.set(count); output.set(cipher, 4); txOffset = 0;
    },
  }) };
  device.gatt = { connected: false, connect: async () => { device.gatt.connected = true; return { getPrimaryService: async () => service }; }, disconnect: () => { device.gatt.connected = false; device.dispatchEvent(new Event('gattserverdisconnected')); } };
  Object.defineProperty(navigator, 'bluetooth', { configurable: true, value: { requestDevice: async () => device } });
  return 'Encrypted GATT fixture installed; dummy key is 12 repeated 32 times. No real Bluetooth device used.';
})()
