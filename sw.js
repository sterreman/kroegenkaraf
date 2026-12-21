/* Service worker van Kroeg & Karaf.
   Maakt de site installeerbaar als app en houdt ze bruikbaar zonder verbinding.

   - Pagina's: eerst het netwerk, zodat je altijd de nieuwste versie ziet. Zonder
     verbinding toont hij de laatst bekeken versie, of anders /offline.
   - data/*.json en assets/*.json: ook eerst het netwerk (de lijst verandert elke nacht),
     met de bewaarde kopie als terugval.
   - CSS, JS, fonts, iconen en beelden: meteen uit de cache, op de achtergrond ververst.
   - /fotos/: bestandsnamen veranderen niet, dus uit de cache zolang ze er staan.
   - /api/*, POST en andere domeinen (kaarttegels) blijven buiten schot.

   Een nieuwe versie uitrollen: verhoog VERSIE. Oude caches worden dan opgeruimd. */
const VERSIE = 'kk-20261221';
const VAST = VERSIE + '-vast';
const PAGINAS = VERSIE + '-paginas';
const BESTANDEN = VERSIE + '-bestanden';
const FOTOS = VERSIE + '-fotos';

const VOORAF = [
  '/',
  '/offline',
  '/assets/fonts/fonts.css',
  '/assets/logo-klein.png',
  '/assets/icon-192.png',
  '/assets/site.webmanifest',
];

// Hoeveel items elke cache maximaal bijhoudt; de oudste gaan eerst weg.
const MAX = { [PAGINAS]: 60, [BESTANDEN]: 120, [FOTOS]: 150 };

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(VAST).then((c) => c.addAll(VOORAF)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((namen) => Promise.all(
        namen.filter((n) => !n.startsWith(VERSIE + '-')).map((n) => caches.delete(n))
      ))
      .then(() => self.clients.claim())
  );
});

async function inkorten(naam) {
  const max = MAX[naam];
  if (!max) return;
  const cache = await caches.open(naam);
  const sleutels = await cache.keys();
  for (let i = 0; i < sleutels.length - max; i++) await cache.delete(sleutels[i]);
}

// Alleen volledige, gewone antwoorden bewaren: geen fouten en geen doorverwijzingen,
// want een doorverwezen antwoord mag een browser niet als pagina tonen.
function bewaarbaar(res) {
  return res && res.ok && res.type === 'basic' && !res.redirected;
}

async function bewaar(naam, request, res) {
  if (!bewaarbaar(res)) return;
  const cache = await caches.open(naam);
  await cache.put(request, res);
  await inkorten(naam);
}

async function paginaEerstNetwerk(event) {
  const request = event.request;
  try {
    const res = await fetch(request);
    event.waitUntil(bewaar(PAGINAS, request, res.clone()));
    return res;
  } catch (fout) {
    return (await caches.match(request))
      || (await caches.match(request, { ignoreSearch: true }))
      || (await caches.match('/offline'));
  }
}

async function dataEerstNetwerk(event) {
  const request = event.request;
  try {
    const res = await fetch(request);
    event.waitUntil(bewaar(BESTANDEN, request, res.clone()));
    return res;
  } catch (fout) {
    const oud = await caches.match(request, { ignoreSearch: true });
    if (oud) return oud;
    throw fout;
  }
}

async function cacheEnVerversen(event, naam) {
  const request = event.request;
  const oud = await caches.match(request);
  const nieuw = fetch(request).then((res) => {
    event.waitUntil(bewaar(naam, request, res.clone()));
    return res;
  });
  if (oud) {
    event.waitUntil(nieuw.catch(() => {}));
    return oud;
  }
  return nieuw;
}

async function cacheEerst(event, naam) {
  const oud = await caches.match(event.request);
  if (oud) return oud;
  const res = await fetch(event.request);
  event.waitUntil(bewaar(naam, event.request, res.clone()));
  return res;
}

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/')) return;
  if (url.pathname === '/sw.js') return;

  if (request.mode === 'navigate') {
    event.respondWith(paginaEerstNetwerk(event));
  } else if (url.pathname.endsWith('.json')) {
    event.respondWith(dataEerstNetwerk(event));
  } else if (url.pathname.startsWith('/fotos/')) {
    event.respondWith(cacheEerst(event, FOTOS));
  } else if (url.pathname.startsWith('/assets/') || url.pathname.endsWith('.png') || url.pathname.endsWith('.ico')) {
    event.respondWith(cacheEnVerversen(event, BESTANDEN));
  }
});
