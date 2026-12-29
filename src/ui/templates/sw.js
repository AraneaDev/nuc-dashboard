const CACHE_NAME = 'nuc-remote-v23';
const SHELL = [
  '/',
  '/manifest.json',
  '/icon-192.png',
  '/icon-512.png',
  '/icon-maskable.png',
  '/apple-touch-icon.png',
  '/assets/img/black-signal.jpg',
  '/assets/fonts/Inter-Regular.ttf',
  '/assets/fonts/Inter-Medium.ttf',
  '/assets/fonts/Inter-SemiBold.ttf',
  '/assets/fonts/Inter-Bold.ttf',
  '/assets/fonts/JetBrainsMono-Regular.ttf',
  '/assets/fonts/JetBrainsMono-SemiBold.ttf',
];

self.addEventListener('install', event => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(SHELL)));
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k))))
      .then(() => clients.claim())
  );
});

// What another app shares comes as a form. It is kept here until the page has asked whether to show it
async function keepShared(request) {
  try {
    const form = await request.formData(), photo = form.get('photo'), box = await caches.open('shared');
    if (photo && photo.size) await box.put('/shared/photo', new Response(photo));
    else await box.put('/shared/words', Response.json(Object.fromEntries(['title', 'text', 'url'].map(k => [k, String(form.get(k) || '').slice(0, 4000)]))));
  } catch (e) { return Response.redirect('/', 303); }
  return Response.redirect('/?shared=1', 303);
}

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method === 'POST' && url.origin === location.origin && url.pathname === '/share') {
    event.respondWith(keepShared(event.request));
    return;
  }
  if (event.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')) {
    return;  // Live data and actions always go to the network
  }
  if (url.pathname.startsWith('/assets/')) {
    // Fonts and artwork: cache first
    event.respondWith(caches.match(event.request).then(hit => hit || fetch(event.request)));
    return;
  }
  // The page itself: network first so updates show up, cache when offline
  event.respondWith(
    fetch(event.request)
      .then(res => {
        const copy = res.clone();
        if (res.ok && !url.search) caches.open(CACHE_NAME).then(cache => cache.put(event.request, copy));
        return res;
      })
      .catch(() => caches.match(event.request, { ignoreSearch: true }))
  );
});
