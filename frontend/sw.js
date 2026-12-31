/*
 * Ormuri AI service worker: opens the app without internet.
 * Installing it saves the app's own files and, in "ormuri-offline", the words, texts and rules used by offline.js;
 * books the reader saves are in "ormuri-books". The last two must survive an update of the app.
 */
const SHELL = 'ormuri-ai-pwa-v4.9';
const KEEP = [SHELL, 'ormuri-offline', 'ormuri-books'];
const FILES = [
  '/',
  '/style.css?v=7.9',
  '/i18n.js?v=7.9',
  '/offline.js?v=7.9',
  '/practice.js?v=7.9',
  '/app.js?v=7.9',
  '/fonts/naskh-arabic.woff2',
  '/fonts/plex-latin.woff2',
  '/fonts/plex-latin-ext.woff2',
  '/covers/prechaak-novel.webp',
  '/covers/first-book.webp',
  '/covers/poetry-collection.webp',
  '/covers/folk-stories.webp',
  '/covers/proverbs-book.webp',
  '/covers/idioms-book.webp',
  '/covers/dictionary-book.webp',
  '/covers/human-rights.webp',
  '/covers/primer-1.webp',
  '/covers/primer-2.webp',
  '/covers/qawaid-bargista.webp',
  '/covers/burki-bayan.webp',
  '/covers/khair-ul-bayan.webp',
  '/covers/roshan-study.webp',
  '/covers/leech-1838.webp',
  '/covers/grierson-1918.webp',
  '/covers/lsi-1921.webp',
  '/covers/lsi-ormuri.webp',
  '/covers/morgenstierne-1926.webp',
  '/covers/morgenstierne-1929.webp',
  '/covers/survey-1992.webp',
  '/covers/dying-languages.webp',
  '/covers/ormuri-language.webp',
  '/covers/efimov-2011.webp',
  '/covers/trofimov-2018.webp',
  '/manifest.json?v=4',
  '/favicon.svg?v=3',
  '/favicon.ico?v=3',
  '/icon-192.png?v=3',
  '/icon-512.png?v=3',
  '/icon-maskable-192.png?v=3',
  '/icon-maskable-512.png?v=3',
  '/apple-touch-icon.png?v=3'
];

/* Part of the installation, so it goes on when the page is closed. If it fails, the app tries again when it is next opened. */
async function saveData() {
  const box = await caches.open('ormuri-offline');
  if (await box.match('/api/offline')) return; // app.js replaces an older copy
  const r = await fetch('/api/offline', { cache: 'no-store' });
  if (r.ok) await box.put('/api/offline', r);
}

self.addEventListener('install', (event) => {
  event.waitUntil(Promise.all([
    caches.open(SHELL).then((cache) => cache.addAll(FILES)),
    saveData().catch(() => {})
  ]).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys()
    .then((names) => Promise.all(names.filter((n) => !KEEP.includes(n)).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});

const keep = (request, response) => {
  if (response.status === 200) {
    const copy = response.clone();
    caches.open(SHELL).then((cache) => cache.put(request, copy));
  }
  return response;
};

/* The newest page when the server answers in time, otherwise the saved one. */
async function page(event) {
  const saved = await caches.match('/');
  const live = fetch(event.request).then((r) => {
    if (r.status >= 500 && saved) return saved.clone();
    return keep('/', r);
  });
  if (!saved) return live;
  event.waitUntil(live.catch(() => {}));
  return Promise.race([live.catch(() => saved), new Promise((done) => setTimeout(done, 4000, saved))]);
}

self.addEventListener('fetch', (event) => {
  const request = event.request, url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')) return;
  if (url.pathname.startsWith('/books/')) {
    // reading and saving go straight to the server; only opening the original file falls back to a saved book
    if (request.mode === 'navigate') event.respondWith(fetch(request).catch(async () => await caches.match(url.pathname) || Response.error()));
    return;
  }
  if (request.mode === 'navigate' && (url.pathname === '/' || url.pathname === '/index.html')) return event.respondWith(page(event));
  // everything else: saved copy at once, refreshed in the background
  event.respondWith(caches.match(request).then((saved) => {
    const live = fetch(request).then((r) => keep(request, r));
    if (!saved) return live;
    event.waitUntil(live.catch(() => {}));
    return saved;
  }));
});
