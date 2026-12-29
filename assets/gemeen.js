/* Wat de lijst en de kaart delen: het laden van de data, het filteren (f en match)
   en de toestand in de url. De bediening zelf staat in filterbalk.js; wat maar op
   een van beide pagina's thuishoort in gids.js of kaart.js. */

const SOORT_ORDER = ['Volkscafé', 'Bruin café', 'Biercafé', 'Eetcafé', 'Muziekcafé',
  'Sportcafé', 'Dans- & feestcafé', 'Stadscafé / Grand Café', 'Cocktail- & wijnbar'];
const PROV_ORDER = [];

/* De statusfilter begint op '_open': gesloten zaken staan standaard niet in beeld.
   In de lijst blijven ze bereikbaar via Meer filters. */
const f = {q: '', p: '', t: '', s: '_open', tags: [], zin: ''};

/* De zoekzin op de startpagina ("en heb zin in ..."): elke keuze is een groep
   kenmerken of soorten, waarvan een zaak er minstens één moet hebben. Zo vindt
   "een spelletje" zowel biljart als darts, terwijl gewone kenmerken (tag=) elk
   apart moeten kloppen. Alleen kenmerken uit scripts/taxonomy.py. */
const ZINNEN = {
  terras: {label: 'een terras', tags: ['Terras', 'Groot terras', 'Verwarmd terras', 'Café met tuin', 'Aan het water']},
  speciaal: {label: 'een trappist of iets speciaals', tags: ['Trappist', 'Speciaalbier', 'Grote bierkaart', 'Brouwerijcafé', 'Belgische bieren'], soorten: ['Biercafé']},
  spel: {label: 'een spelletje', tags: ['Biljart', 'Darts', 'Kicker', 'Pool', 'Kaarten', 'Volksspelen']},
  sport: {label: 'de koers of de match', tags: ['Sport op tv', 'Supporterscafé', 'Wielercafé'], soorten: ['Sportcafé']},
  muziek: {label: 'live muziek', tags: ['Live muziek', 'Jazz', 'Rock'], soorten: ['Muziekcafé']},
  geschiedenis: {label: 'een café met geschiedenis', tags: ['Historisch', 'Erfgoed', 'Authentiek interieur']},
  wandeling: {label: 'een glas na een wandeling', tags: ['Wandelcafé', 'Fietscafé']},
  laat: {label: 'nog iets laat', tags: ['Late night']},
  volks: {label: 'een volks café', tags: ['Dorpscafé', 'Buurtcafé', 'Stamcafé'], soorten: ['Volkscafé', 'Bruin café']}
};
function pastBijZin(d, zin) {
  const z = ZINNEN[zin];
  if (!z) return true;
  return (d.tags || []).some(t => z.tags.includes(t)) || (z.soorten || []).includes(d.t);
}

let DATA = [];
/* Alle gemeenten en deelgemeenten, genormaliseerd, voor de zoekfunctie. */
const PLAATSEN = new Set();

/* Accenten en apostrofs vallen weg, zodat "'t Boshuisje", "\u2019t boshuisje" en "t boshuisje"
   hetzelfde zoeken (de apostrof staat in de data recht, op een gsm vaak gekruld). */
const norm = s => (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f'\u2019\u2018`\u00b4]/g, '');
/* Voor het zoeken telt ook leestekens niet mee: streepjes, punten, slashes en & worden
   een spatie, zodat "hoek city" ook "Hoek-City" vindt en "sint niklaas" "Sint-Niklaas".
   _ks is dezelfde sleutel zonder spaties, zodat ook "hoekcity" werkt. */
const zoekNorm = s => norm(s).replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const zonderSpatie = s => s.replace(/ /g, '');
const alleWoorden = (k, q) => {
  const w = q.split(' ').filter(Boolean);
  return w.length > 1 && w.every(x => k.includes(x));
};
const esc = s => (s || '').replace(/[&<>"]/g, c =>
  ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

/* Zomer- en winterbars blijven het hele jaar Geverifieerd in de csv. Buiten hun seizoen
   horen ze niet bij wat er nu in de buurt open is. Zelfde maanden als SEIZOENEN in
   scripts/cafepaginas.py; een zaak met beide tags is alleen in april en oktober dicht. */
const SEIZOENEN = {Zomerbar: [5, 6, 7, 8, 9], Winterbar: [11, 12, 1, 2, 3]};
function buitenSeizoen(d, nu = new Date()) {
  const tags = (d.tags || []).filter(t => SEIZOENEN[t]);
  if (!tags.length || d.s === 'Gesloten') return false;
  const maand = nu.getMonth() + 1;
  return !tags.some(t => SEIZOENEN[t].includes(maand));
}

/* Een aangekondigde opening ('op' in de data, uit "Opent:" in de Notitie). Zolang de zaak
   Te checken is: tot en met de dag of maand van de opening "Opent op ..." of "Opent in ...",
   daarna "Opening aangekondigd" (nog niet bevestigd). Zelfde regel als opening() in
   scripts/cafepaginas.py en in start.js. */
function openingInfo(d) {
  const m = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(d.op || '');
  if (d.s !== 'Te checken' || !m) return null;
  const mnd = maandNaam(+m[2] - 1);
  const einde = m[3] ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(+m[1], +m[2], 0);
  const nu = new Date(); nu.setHours(0, 0, 0, 0);
  const tekst = m[3] ? T('op {d} {m} {j}', {d: +m[3], m: mnd, j: m[1]}) : T('in {m} {j}', {m: mnd, j: m[1]});
  const binnenkort = nu <= einde;
  return {binnenkort, tekst, label: binnenkort ? T('Opent {t}', {t: tekst}) : T('Opening aangekondigd')};
}

function mapsUrl(d) {
  return 'https://www.google.com/maps/search/?api=1&query='
    + encodeURIComponent([d.n, d.a, d.g, 'België'].filter(Boolean).join(', '));
}
function match(d) {
  if (f.p && d.p !== f.p) return false;
  if (f.t === '_geen' ? d.t : (f.t && d.t !== f.t)) return false;
  if (f.s === '_open' ? d.s === 'Gesloten' : (f.s && d.s !== f.s)) return false;
  if (f.tags.some(tag => !(d.tags || []).includes(tag))) return false;
  if (f.zin && !pastBijZin(d, f.zin)) return false;
  if (f.q) {
    /* Is de zoekterm precies een gemeente of deelgemeente, dan tellen alleen de
       zaken uit die plaats. Anders duikt bij "Haacht" ook een Gents café op
       omdat brouwerij Haacht in de beschrijving staat. */
    const q = zoekNorm(f.q);
    if (PLAATSEN.has(q)) return d._g.includes(q);
    zoeksleutel(d);
    /* Eerst de hele zoekterm als één stuk tekst (of zonder spaties: "cd4you").
       Lukt dat niet, dan volstaat het dat elk woord ergens voorkomt, zodat
       "heist op den berg mechel" ook De Kosmonaut aan de Mechelsesteenweg vindt. */
    if (!(d._k.includes(q) || d._ks.includes(zonderSpatie(q)) || alleWoorden(d._k, q))) return false;
  }
  return true;
}

/* De zoekopdracht en de filters in de url, zodat een link deelbaar is en de lijst
   en de kaart dezelfde selectie tonen: ?q=haacht&p=Antwerpen&t=Volkscafé&tag=Terras&zin=spel.
   De standaardstatus (zonder gesloten zaken) komt er niet in. */
function leesStaat(zoek) {
  const u = new URLSearchParams(zoek === undefined ? location.search : zoek);
  const q = u.get('q') || '';
  f.q = norm(q);
  f.p = u.get('p') || '';
  f.t = u.get('t') || '';
  f.s = u.has('s') ? (u.get('s') === 'alles' ? '' : u.get('s')) : '_open';
  f.tags = u.getAll('tag').filter(Boolean);
  f.zin = ZINNEN[u.get('zin')] ? u.get('zin') : '';
  return q;
}
function staatQuery(ruweQ) {
  const u = new URLSearchParams();
  if ((ruweQ || '').trim()) u.set('q', ruweQ.trim());
  if (f.p) u.set('p', f.p);
  if (f.t) u.set('t', f.t);
  if (f.s !== '_open') u.set('s', f.s || 'alles');
  f.tags.forEach(tag => u.append('tag', tag));
  if (f.zin) u.set('zin', f.zin);
  const s = u.toString();
  return s ? '?' + s : '';
}

/* De zoeksleutel van een zaak: _k en _ks, over de hele tekst. Voor vijfduizend zaken
   samen is dat veel werk, dus pas als er gezocht wordt, of vooraf in kleine stukken
   zodra de pagina er staat. Zo wacht niemand erop. */
function zoeksleutel(d) {
  if (d._k !== undefined) return;
  /* Op een Franse of Engelse pagina zoek je ook op de namen in die taal:
     Mons, Liège, Anvers, café brun, terrasse. */
  const vertaald = TAAL === 'nl' ? [] : [TP(d.g), T(d.p), T(d.t || ''), ...d.tags.map(t => T(t))];
  d._k = zoekNorm([d.n, d.g, d.p, d.a, d.i, d.t, ...d.tags, ...vertaald].join(' '));
  d._ks = zonderSpatie(d._k);
}
/* Safari kent requestIdleCallback niet. */
const straks = window.requestIdleCallback
  ? fn => requestIdleCallback(fn, {timeout: 400}) : fn => setTimeout(fn, 16);
function zoeksleutelsVooraf(i = 0) {
  straks(() => {
    const tot = Math.min(i + 100, DATA.length);
    for (; i < tot; i++) zoeksleutel(DATA[i]);
    if (i < DATA.length) zoeksleutelsVooraf(i);
  });
}

/* Een gedeelde json voor beide pagina's, zodat de browser ze maar een keer haalt.
   De zoeksleutel wordt hier gezet en niet in het bouwscript: dat scheelt bijna
   een derde van het bestand. */
function laadData(dan, fout) {
  fetch('/data/zaken.json')
    .then(r => { if (!r.ok) throw new Error(r.status + ' ' + r.statusText); return r.json(); })
    .then(rijen => {
      DATA = rijen;
      /* Provincies en gemeenten keren duizenden keren terug: elk woord maar een keer omzetten. */
      const woorden = new Map();
      const sorteerwoord = s => {
        let w = woorden.get(s);
        if (w === undefined) woorden.set(s, w = norm(s).replace(/^[^a-z0-9]+/, ''));
        return w;
      };
      const volgorde = new Intl.Collator('nl', {sensitivity: 'base'}).compare;
      const alfabetisch = (a, b) => a === b ? 0 : volgorde(sorteerwoord(a), sorteerwoord(b));
      DATA.sort((a, b) =>
        alfabetisch(a.p, b.p)
        || Number(!a.g) - Number(!b.g)
        || alfabetisch(a.g, b.g)
        || alfabetisch(a.n, b.n));
      const plaatsdelen = new Map();
      DATA.forEach((d, i) => {
        d.tags = Array.isArray(d.tags) ? [...new Set(d.tags.filter(t => typeof t === 'string' && t))] : [];
        if (!plaatsdelen.has(d.g)) {
          const delen = [...new Set([d.g, TP(d.g)].join('(').split(/[()]/).map(x => zoekNorm(x)).filter(Boolean))];
          delen.forEach(x => PLAATSEN.add(x));
          plaatsdelen.set(d.g, delen);
        }
        d._g = plaatsdelen.get(d.g);
        d._i = i;
        if (!PROV_ORDER.includes(d.p)) PROV_ORDER.push(d.p);
      });
      dan();
      zoeksleutelsVooraf();
    })
    .catch(err => {
      console.error('zaken.json kwam niet binnen:', err);
      if (fout) fout(err);
      else document.getElementById('laadfout').hidden = false;
    });
}

/* ---- plaatsen met hun ligging (afspreken, en zoeken rond een adres op de kaart)
   Een plaats is een gemeente of deelgemeente zoals ze in de gids staat. Haar
   ligging is de mediaan van de cafés die er liggen: zo trekt één verkeerde
   coördinaat het punt niet scheef. Een hoofdgemeente zonder eigen cafés krijgt
   de mediaan van de cafés in haar deelgemeenten. */
const PLAATS = new Map();   /* label -> {label, p, ll: [lat, lon]} */

const sleutel = s => norm(s).replace(/[^a-z0-9]/g, '');
const mediaan = xs => {
  const s = [...xs].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

function bouwPlaatsen() {
  const eigen = new Map(), binnen = new Map(), prov = new Map();
  const voeg = (m, k, d) => { if (!m.has(k)) m.set(k, []); m.get(k).push([d.lat, d.lon]); };
  for (const d of DATA) {
    if (!d.lat || !d.g) continue;
    voeg(eigen, d.g, d);
    if (!prov.has(d.g)) prov.set(d.g, d.p);
    const hoofd = (d.g.match(/\(([^)]+)\)\s*$/) || [])[1];
    if (hoofd) {
      voeg(binnen, hoofd.trim(), d);
      if (!prov.has(hoofd.trim())) prov.set(hoofd.trim(), d.p);
    }
  }
  for (const [label, pts] of [...binnen, ...eigen]) {
    PLAATS.set(label, {label, p: prov.get(label),
      ll: [mediaan(pts.map(x => x[0])), mediaan(pts.map(x => x[1]))]});
  }
}

/* Wat iemand typt, terug naar een plaats uit de gids. Eerst de volledige naam,
   dan de deelgemeente zonder haakjes ("Grembergen"), dan het begin van een naam
   als dat maar op één plaats past ("Sint-Nik"). */
function vindPlaats(tekst) {
  const k = sleutel(tekst);
  if (!k) return null;
  const alle = [...PLAATS.values()];
  /* De naam in de taal van de pagina telt ook: Mons vindt Bergen, Liège vindt Luik. */
  const namen = x => [x.label, TP(x.label)];
  const exact = alle.find(x => namen(x).some(n => sleutel(n) === k));
  if (exact) return exact;
  const deel = alle.filter(x => namen(x).some(n => sleutel(n.split('(')[0]) === k));
  if (deel.length) return deel.sort((a, b) => a.label.length - b.label.length)[0];
  const begin = alle.filter(x => sleutel(x.label).startsWith(k));
  return begin.length === 1 ? begin[0] : null;
}
