import {SERVICE,INFO,RX,TX,sessionKeys,encryptRequest,decryptResponse,fragments,Reassembly} from './protocol.js';
export class BleTransport extends EventTarget {
  device=null; keys=null; salt=null; counter=0; busy=false;
  get connected() { return !!(this.device?.gatt?.connected && this.keys); }
  // requestDevice runs before any await so the user gesture is retained.
  async connect(owner) {
    if (!isSecureContext || !navigator.bluetooth) throw new Error('请使用安卓 Chrome，并从可信 HTTPS 地址首次打开控制台');
    if (this.device?.gatt?.connected) this.disconnect();
    const device=await navigator.bluetooth.requestDevice({filters:[{services:[SERVICE]}]});
    this.device=device;
    device.addEventListener('gattserverdisconnected',()=>{
      if (this.device!==device) return;
      this.keys=null; this.dispatchEvent(new Event('disconnect'));
    });
    try {
      const server=await device.gatt.connect(),service=await server.getPrimaryService(SERVICE);
      const info=await (await service.getCharacteristic(INFO)).readValue();
      if (info.byteLength!==17 || info.getUint8(0)!==1) throw new Error('不支持的板端蓝牙协议');
      this.salt=new Uint8Array(info.buffer,info.byteOffset+1,16).slice();
      this.rx=await service.getCharacteristic(RX); this.tx=await service.getCharacteristic(TX);
      this.keys=await sessionKeys(await owner,this.salt); this.counter=0;
      return await this.request({op:'status'}); // Mutual possession proof, not mere pairing.
    } catch(e) { this.disconnect(); throw e; }
  }
  disconnect() { this.keys=null; this.device?.gatt?.disconnect(); }
  async request(body) {
    if (!this.connected) throw new Error('请先连接蓝牙');
    if (this.busy) throw new Error('上一操作尚未完成');
    this.busy=true;
    try {
      const counter=++this.counter,keys=this.keys,salt=this.salt;
      const packet=await encryptRequest(keys,salt,counter,body);
      for (const frame of fragments(packet)) await this.rx.writeValueWithResponse(frame);
      const reassembly=new Reassembly(),deadline=Date.now()+90000;
      while (Date.now()<deadline) {
        const frame=await this.tx.readValue(),reply=reassembly.push(frame);
        if (reply) return await decryptResponse(keys,salt,counter,reply);
        if (frame.getUint16(2,true)===0) await new Promise(resolve=>setTimeout(resolve,150));
      }
      throw new Error('响应超时');
    } catch(e) {
      this.disconnect();
      throw new Error(`连接或认证失败，操作结果可能未知，未自动重试。重新连接后先刷新状态。${e.name==='OperationError'?'（密钥或密文校验失败）':''}`);
    } finally { this.busy=false; }
  }
}
