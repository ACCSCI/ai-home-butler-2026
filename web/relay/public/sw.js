// Minimal Relay Service Worker to enable PWA installation without caching authenticated HTML or APIs.
self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', () => {
  // Pass through to network; auth & API traffic are never cached here.
});
