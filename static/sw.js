// Simple service worker for offline shell caching and mobile PWA install
const CACHE_NAME = 'aequlvion-v1';

self.addEventListener('install', (event) => {
    self.skipWaiting();
});

self.addEventListener('activate', (event) => {
    event.waitUntil(clients.claim());
});

self.addEventListener('fetch', (event) => {
    // Pass-through to network with graceful fallback
    event.respondWith(fetch(event.request).catch(() => caches.match(event.request)));
});
