export const SERVICE = '4c415700-6e61-4e6f-9000-000000000001';
export const INFO = SERVICE.slice(0, -1) + '2';
export const RX = SERVICE.slice(0, -1) + '3';
export const TX = SERVICE.slice(0, -1) + '4';
const encoder = new TextEncoder();
export function hexKey(hex) {
  if (!/^[a-f0-9]{64}$/i.test(hex)) throw new Error('所有者密钥必须是 64 位十六进制字符');
  return Uint8Array.from(hex.match(/../g), x => parseInt(x, 16));
}
export async function importOwner(hex) {
  const bytes = hexKey(hex);
  try { return await crypto.subtle.importKey('raw', bytes, 'HKDF', false, ['deriveKey']); }
  finally { bytes.fill(0); }
}
export async function sessionKeys(owner, salt) {
  if (salt.length !== 16) throw new Error('无效会话');
  const derive = direction => crypto.subtle.deriveKey({name:'HKDF', hash:'SHA-256', salt,
    info:encoder.encode(`nano-ble-owner-v1/${direction}`)}, owner,
    {name:'AES-GCM', length:256}, false, direction === 'request' ? ['encrypt'] : ['decrypt']);
  return {request:await derive('request'), response:await derive('response')};
}
export function parameters(salt, counter) {
  if (!Number.isInteger(counter) || counter < 1 || counter > 0xffffffff) throw new Error('会话已过期，请重新连接');
  const iv = new Uint8Array(12), additionalData = new Uint8Array(20);
  new DataView(iv.buffer).setUint32(8, counter, true);
  additionalData.set(salt); new DataView(additionalData.buffer).setUint32(16, counter, true);
  return {name:'AES-GCM', iv, additionalData, tagLength:128};
}
export async function encryptRequest(keys, salt, counter, request) {
  const plain = encoder.encode(JSON.stringify(request));
  if (plain.length > 8172) throw new Error('请求过长');
  try {
    const cipher = new Uint8Array(await crypto.subtle.encrypt(parameters(salt,counter), keys.request, plain));
    const packet = new Uint8Array(cipher.length+4);
    new DataView(packet.buffer).setUint32(0,counter,true); packet.set(cipher,4); return packet;
  } finally { plain.fill(0); }
}
export async function decryptResponse(keys, salt, counter, packet) {
  if (packet.length < 20 || new DataView(packet.buffer,packet.byteOffset).getUint32(0,true) !== counter)
    throw new Error('响应序号错误');
  const plain = new Uint8Array(await crypto.subtle.decrypt(parameters(salt,counter), keys.response, packet.subarray(4)));
  try { return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(plain)); }
  finally { plain.fill(0); }
}
export function* fragments(packet) {
  for (let offset=0;offset<packet.length;offset+=16) {
    const payload=packet.subarray(offset,offset+16), frame=new Uint8Array(payload.length+4);
    const header=new DataView(frame.buffer); header.setUint16(0,offset,true); header.setUint16(2,packet.length,true);
    frame.set(payload,4); yield frame;
  }
}
export class Reassembly {
  constructor() { this.buffer=null; this.offset=0; }
  push(frame) {
    if (frame.byteLength<4 || frame.byteLength>128) throw new Error('无效分片');
    const offset=frame.getUint16(0,true),total=frame.getUint16(2,true);
    if (!total && frame.byteLength===4 && !this.offset) return null;
    if (total<20 || total>24576 || offset!==this.offset || frame.byteLength<=4) throw new Error('分片顺序错误');
    if (!this.buffer) this.buffer=new Uint8Array(total);
    const count=frame.byteLength-4;
    if (this.buffer.length!==total || offset+count>total) throw new Error('分片长度错误');
    this.buffer.set(new Uint8Array(frame.buffer,frame.byteOffset+4,count),offset); this.offset+=count;
    return this.offset===total ? this.buffer : null;
  }
}
