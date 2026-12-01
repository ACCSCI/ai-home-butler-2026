import {test} from 'node:test';
import assert from 'node:assert/strict';
import {hkdfSync,createDecipheriv,createCipheriv} from 'node:crypto';
import {importOwner,sessionKeys,encryptRequest,decryptResponse,fragments,Reassembly,parameters,hexKey} from '../protocol.js';
const hex='12'.repeat(32),salt=new Uint8Array(16).fill(34);
test('non-extractable owner key and interoperable HKDF / AES-256-GCM',async()=>{
  const owner=await importOwner(hex);assert.equal(owner.extractable,false);
  const keys=await sessionKeys(owner,salt),request={op:'status',text:'中文'};
  const packet=await encryptRequest(keys,salt,1,request),{iv,additionalData}=parameters(salt,1);
  const key=Buffer.from(hkdfSync('sha256',Buffer.from(hex,'hex'),salt,'nano-ble-owner-v1/request',32));
  const decipher=createDecipheriv('aes-256-gcm',key,iv);decipher.setAAD(additionalData);decipher.setAuthTag(packet.slice(-16));
  assert.deepEqual(JSON.parse(Buffer.concat([decipher.update(packet.slice(4,-16)),decipher.final()])),request);
  const responseKey=Buffer.from(hkdfSync('sha256',Buffer.from(hex,'hex'),salt,'nano-ble-owner-v1/response',32));
  const cipher=createCipheriv('aes-256-gcm',responseKey,iv);cipher.setAAD(additionalData);
  const response=Buffer.concat([Buffer.from([1,0,0,0]),cipher.update('{"ok":true}'),cipher.final(),cipher.getAuthTag()]);
  assert.deepEqual(await decryptResponse(keys,salt,1,response),{ok:true});
  response[5]^=1;await assert.rejects(()=>decryptResponse(keys,salt,1,response));
  await assert.rejects(()=>decryptResponse(keys,salt,2,response));
});
test('fresh salt changes session keys; wrong owner fails',async()=>{
  const keys=await sessionKeys(await importOwner(hex),salt);
  const other=await sessionKeys(await importOwner('34'.repeat(32)),salt);
  const changed=await sessionKeys(await importOwner(hex),new Uint8Array(16));
  const a=await encryptRequest(keys,salt,1,{op:'status'});
  assert.notDeepEqual(a,await encryptRequest(other,salt,1,{op:'status'}));
  assert.notDeepEqual(a,await encryptRequest(changed,new Uint8Array(16),1,{op:'status'}));
});
test('all packet boundaries reassemble; malformed frames fail closed',()=>{
  for(const size of [20,21,32,33,8192,24576]){
    const packet=new Uint8Array(size).map((_,i)=>i%256),r=new Reassembly();let result;
    for(const frame of fragments(packet)){assert.ok(frame.length<=20);result=r.push(new DataView(frame.buffer));}
    assert.deepEqual(result,packet);
  }
  const r=new Reassembly();assert.equal(r.push(new DataView(new ArrayBuffer(4))),null);
  assert.throws(()=>r.push(new DataView(new ArrayBuffer(3))));
  const frames=[...fragments(new Uint8Array(50))];assert.throws(()=>new Reassembly().push(new DataView(frames[1].buffer)));
  r.push(new DataView(frames[0].buffer));assert.throws(()=>r.push(new DataView(frames[0].buffer)));
});
test('input and nonce bounds',()=>{
  assert.throws(()=>hexKey('password'));assert.throws(()=>parameters(salt,0));assert.throws(()=>parameters(salt,0x100000000));
});
