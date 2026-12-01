// Explicit opt-in only. Store a non-extractable CryptoKey, never the raw key.
function database() {
  return new Promise((resolve,reject)=>{
    const request=indexedDB.open('nano-owner-keys',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('keys');
    request.onsuccess=()=>resolve(request.result); request.onerror=()=>reject(request.error);
  });
}
export async function keyStore(mode,key) {
  const db=await database();
  try {
    return await new Promise((resolve,reject)=>{
      const tx=db.transaction('keys',mode==='get'?'readonly':'readwrite'),store=tx.objectStore('keys');
      const request=mode==='get'?store.get('owner'):mode==='save'?store.put(key,'owner'):store.delete('owner');
      tx.oncomplete=()=>resolve(request.result); tx.onerror=()=>reject(tx.error); tx.onabort=()=>reject(tx.error);
    });
  } finally { db.close(); }
}
