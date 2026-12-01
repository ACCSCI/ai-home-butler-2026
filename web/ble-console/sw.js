const CACHE='claw-ui-shell-__BUILD__';
const FILES=['./','index.html','favicon.ico','manifest.webmanifest','icon.svg','marked.umd.min.js','purify.min.js'];
const urls=FILES.map(path=>new URL(path,self.registration.scope).href);
self.addEventListener('install',event=>{
  // addAll is atomic: failed download does not activate an incomplete shell.
  // Updates wait for old clients to close; do not replace code mid-operation.
  event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(urls.map(url=>new Request(url,{cache:'reload'})))));
});
self.addEventListener('activate',event=>event.waitUntil((async()=>{
  for (const key of await caches.keys()) if((key.startsWith('nano-ble-shell-')||key.startsWith('claw-ui-shell-'))&&key!==CACHE) await caches.delete(key);
  await self.clients.claim();
})()));
self.addEventListener('fetch',event=>{
  if(event.request.method!=='GET')return;
  const url=new URL(event.request.url);
  // Claw UI uses hash routes; navigation Requests may retain their fragment.
  // Normalize only the fragment, never query strings or API paths.
  url.hash='';
  // Strict allowlist: never cache network API calls, passwords or responses.
  if(!urls.includes(url.href))return;
  event.respondWith(caches.open(CACHE).then(async cache=>(await cache.match(url.href))||fetch(event.request)));
});
self.addEventListener('message',event=>{
  if(event.data!=='CACHE_STATUS'||!event.ports[0])return;
  event.waitUntil((async()=>{
    const cache=await caches.open(CACHE),checks=await Promise.all(urls.map(url=>cache.match(url)));
    event.ports[0].postMessage({ready:checks.every(Boolean),version:CACHE});
  })());
});
