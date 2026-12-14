/* De startpagina. Bovenaan de zoekzin ("Ik ben in ... en heb zin in ..."), die een
   gewoon formulier naar /lijst is; daaronder de kaart van vandaag (zes zaken, met een
   knop voor zes andere), Pas open en Binnenkort open, de artikels van Op pad uit
   assets/oppad.json (via oppad.js), de laatste ronde en de provincies.

   Alles komt uit data/start.json, dat cafepaginas.py bij de bouw maakt: een paar
   kilobyte in plaats van de hele zaken.json. Ontbreekt dat bestand (een lokale
   kopie zonder bouw), dan valt de pagina terug op zaken.json en assets/ontdek.json. */

const ZES = 6;
const $ = id => document.getElementById(id);
const esc = s => (s || '').replace(/[&<>"]/g, c =>
  ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

/* Kort een tekst af op een woordgrens. De css kapt anders midden in een woord
   af ("sind…") wanneer de tekst langer is dan de regels die er passen. */
function kortAf(t, n) {
  t = (t || '').trim();
  if (t.length <= n) return t;
  return t.slice(0, n).replace(/\s+\S*$/, '').replace(/[,;:.]+$/, '') + '…';
}

function eersteZin(info) {
  const t = (info || '').split(/\r?\n/)[0].trim();
  const m = t.match(/^(.+?[a-zà-ÿ0-9)]{2}[.!?])\s+[A-ZÀ-Ý'‘]/);
  let zin = (m ? m[1] : t).trim();
  if (zin.length > 160) zin = zin.slice(0, 160).replace(/\s+\S*$/, '').replace(/[,;:.]$/, '') + '…';
  return zin;
}

/* Dagnummer in de eigen tijdzone van de bezoeker: om middernacht wisselt het. */
function dagNummer(d) {
  return Math.floor(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 864e5);
}

/* Kleine voorspelbare toevalsgenerator: met hetzelfde zaadje krijgt elke
   bezoeker dezelfde volgorde. */
function toeval(zaad) {
  let a = zaad >>> 0;
  return () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function geschud(pool, ronde) {
  const r = toeval(ronde * 2654435761), rij = pool.slice();
  for (let k = rij.length - 1; k > 0; k--) {
    const j = Math.floor(r() * (k + 1));
    [rij[k], rij[j]] = [rij[j], rij[k]];
  }
  return rij;
}

/* Elke dag zes andere zaken. De pool wordt per ronde geschud en dag na dag
   afgelopen, zodat elke zaak aan de beurt komt voor er een terugkeert. Door het
   schudden staan de provincies vanzelf door elkaar. */
function ontdekPool(zaken) {
  return zaken.filter(d => d.s === 'Geverifieerd' && d.u && d.i)
    .sort((x, y) => (x.id || x.u).localeCompare(y.id || y.u));
}

/* Het rooster uit start.json (zie ontdek_rooster in cafepaginas.py): de bouw
   houdt per nacht bij welke zaken al aan de beurt waren, zodat elke zaak één keer
   per ronde komt, ook als de pool groeit. Op dag d staan de zes ID's vanaf plek
   (d - start) * 6 - offset in de aaneengeschakelde rondes.

   `verder` telt de klikken op "Toon zes andere". Die nemen zaken uit de tweede
   helft van wat nog komt, niet die van morgen: anders zie je morgen gewoon terug
   wat je vandaag doorklikte. */
function dagVan(iso) {
  const [j, m, d] = iso.split('-').map(Number);
  return Math.floor(Date.UTC(j, m - 1, d) / 864e5);
}

function kiesRooster(rooster, perId, verder = 0, per = ZES) {
  const rij = [].concat(...(rooster.rondes || []));
  const n = rij.length;
  if (!n) return [];
  let p = (dagNummer(new Date()) - dagVan(rooster.start)) * per - (rooster.offset || 0);
  p = Math.max(0, p);
  if (verder) {
    // de helft van wat er in de huidige ronde nog komt: ver genoeg weg om er de
    // komende weken niet terug op te botsen, en nog in deze ronde
    let einde = 0;
    for (const r of rooster.rondes) { einde += r.length; if (einde > p) break; }
    p += Math.max(per, Math.floor((Math.min(einde, n) - p) / 2)) + (verder - 1) * per;
  }
  const keuze = [];
  for (let k = 0; keuze.length < Math.min(n, per) && k < n; k++) {
    const d = perId[rij[(p + k) % n]];
    if (d && !keuze.includes(d)) keuze.push(d);
  }
  return keuze;
}

/* Zonder rooster (een lokale kopie zonder bouw): de oude berekening op de pool.
   Ook hier lopen de klikken niet vooruit op de volgende dagen. */
function kies(pool, verder = 0) {
  if (!pool.length) return [];
  const n = pool.length, keuze = [];
  const pos = dagNummer(new Date()) * ZES + (verder ? Math.floor(n / 2) + (verder - 1) * ZES : 0);
  for (let k = 0; keuze.length < Math.min(n, ZES) && k < n * 2; k++) {
    const p = pos + k;
    const d = geschud(pool, Math.floor(p / n))[p % n];
    if (!keuze.includes(d)) keuze.push(d);
  }
  return keuze;
}

/* ---- laatste ronde -----------------------------------------------------------
   Elke dag één verdwenen café uit assets/laatsteronde.json, in een geschudde
   volgorde zodat elke zaak aan de beurt komt voor er een terugkeert. Een zaak komt pas
   aan de beurt als ze minstens drie maanden dicht is: "Gesloten op" mag een
   datum, een maand of alleen een jaar zijn, en telt dan vanaf het einde ervan. */
const MAANDEN = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli',
  'augustus', 'september', 'oktober', 'november', 'december'];

function sluiting(z) {
  const m = /^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?/.exec(z || '');
  if (!m) return {einde: new Date(0), tekst: 'gesloten'};
  const [, j, mnd, dag] = m;
  if (dag) return {einde: new Date(+j, +mnd - 1, +dag),
    tekst: `gesloten op ${+dag} ${MAANDEN[+mnd - 1]} ${j}`};
  if (mnd) return {einde: new Date(+j, +mnd, 0), tekst: `gesloten in ${MAANDEN[+mnd - 1]} ${j}`};
  return {einde: new Date(+j, 11, 31), tekst: `gesloten in ${j}`};
}

/* Welk verdwenen café vandaag aan de beurt is: uit het rooster van de bouw
   (een per dag, elk een keer per ronde), anders de oude berekening. De knop
   "Een ander verdwenen café" loopt verder in hetzelfde rooster, net als bij
   Ontdek in de tweede helft van de ronde, zodat je morgen niet terugziet wat
   je vandaag doorklikte. */
function tekenRonde(pool, rooster) {
  const grens = new Date();
  grens.setMonth(grens.getMonth() - 3);
  const kand = (pool || []).filter(d => d.u && d.i && sluiting(d.z).einde <= grens);
  if (!kand.length) return;
  kand.sort((x, y) => (x.id || x.u).localeCompare(y.id || y.u));
  const perId = {};
  kand.forEach(d => { if (d.id) perId[d.id] = d; });
  const geldig = rooster && Array.isArray(rooster.rondes) && rooster.start ? rooster : null;
  const kiesRonde = verder => {
    const k = geldig ? kiesRooster(geldig, perId, verder, 1) : [];
    if (k.length) return k[0];
    const n = kand.length, pos = dagNummer(new Date()) + (verder ? Math.floor(n / 2) + verder - 1 : 0);
    return geschud(kand, Math.floor(pos / n))[pos % n];
  };
  let verder = 0;
  const teken = () => {
    const d = kiesRonde(verder);
    $('ronde').innerHTML = `<div class="ronde">`
      + (d.foto ? `<img class="rfoto" src="fotos/${esc(d.foto)}-klein.avif" alt="" width="88" height="88" loading="lazy" decoding="async">` : '')
      + `<h3 class="rnaam"><a href="/${esc(d.u)}/">${esc(d.n)}</a></h3>`
      + `<p class="rplaats">${esc(d.g || d.p)} · ${esc(sluiting(d.z).tekst)}</p>`
      + `<p class="rreden">${esc(d.k || eersteZin(d.i))}</p>`
      + `<p class="racties"><a href="/${esc(d.u)}/">Lees het verhaal</a>`
      + (d.oproep ? `<a href="${esc(d.oproep)}">Ken je dit café? Stuur je eigen oude foto</a>` : '')
      + (kand.length > 1 ? `<button type="button" id="rondeander">`
        + `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4v5h-5"/></svg>`
        + `Een ander verdwenen café</button>` : '')
      + '</p>'
      + (d.buur ? `<p class="rbuur">Nog open in de buurt: <a href="/${esc(d.buur.u)}/">${esc(d.buur.n)}</a>`
        + ` <span>(${esc(d.buur.a)}${d.buur.g && d.buur.g !== d.g ? ', ' + esc(d.buur.g) : ''})</span></p>` : '')
      + '</div>';
    $('verhalen').hidden = false;
    const knop = $('rondeander');
    if (knop) knop.addEventListener('click', () => {
      verder++;
      teken();
      $('rondestatus').textContent = 'Een ander verdwenen café getoond.';
      const a = document.querySelector('#ronde .rnaam a');
      if (a) a.focus({preventScroll: true});
    });
  };
  teken();
}

/* ---- pas open en binnenkort open ------------------------------------------------
   Pas open: de recent (her)geopende zaken uit assets/nieuwopen.json, de recentste
   eerst. Binnenkort open, een eigen blok eronder: de zaken uit start.binnenkort (met
   'op' als JJJJ-MM of JJJJ-MM-DD), de vroegste eerst. "sinds" is een maand (JJJJ-MM); de tegel
   toont alleen wat de voorbije zes maanden opende. Een opening staat erin vanaf 90
   dagen vooraf en blijft nog 30 dagen na de datum staan zolang niemand ze bevestigd
   heeft (dan als "aangekondigd"). Dat rekent de pagina zelf, zodat de tegel niet
   veroudert als er een tijd geen nieuwe bouw is. Eerst zes, met een knop voor de rest. */
const PAS_OPEN_MAANDEN = 6;
const BINNENKORT_DAGEN = 90, AANGEKONDIGD_DAGEN = 30;

function binnenkortPool(rij) {
  const nu = new Date(); nu.setHours(0, 0, 0, 0);
  const dag = 864e5;
  return (rij || []).map(d => {
    const m = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(d.op || '');
    if (!d.u || !m) return null;
    const begin = new Date(+m[1], +m[2] - 1, m[3] ? +m[3] : 1);
    const einde = m[3] ? begin : new Date(+m[1], +m[2], 0);
    if (begin - nu > BINNENKORT_DAGEN * dag || nu - einde > AANGEKONDIGD_DAGEN * dag) return null;
    return Object.assign({}, d, {_begin: begin, _vroeg: nu <= einde,
      _tekst: (m[3] ? +m[3] + ' ' : '') + MAANDEN[+m[2] - 1] + ' ' + m[1]});
  }).filter(Boolean).sort((x, y) => x._begin - y._begin);
}

function pasOpenPool(rij) {
  const nu = new Date(), deze = nu.getFullYear() * 12 + nu.getMonth(), grens = deze - PAS_OPEN_MAANDEN;
  /* een (her)opening in een latere maand is nog niet "pas open": die hoort bij Binnenkort open */
  return (rij || []).filter(d => {
    const m = /^(\d{4})-(\d{2})$/.exec(d.sinds || '');
    const maand = m ? +m[1] * 12 + (+m[2] - 1) : 0;
    return d.u && m && maand > grens && maand <= deze;
  });
}

const MND_KORT = ['JAN', 'FEB', 'MRT', 'APR', 'MEI', 'JUN', 'JUL', 'AUG', 'SEP', 'OKT', 'NOV', 'DEC'];

/* Pas open: soort en maand bovenaan, dan naam, plaats en een korte tekst.
   Binnenkort open: als een vertrekbord, de datum groot vooraan. */
function pasOpenKaart(d) {
  if (d._tekst) {
    const b = d._begin, metDag = /^\d{4}-\d{2}-\d{2}$/.test(d.op || '');
    const datum = metDag ? `${b.getDate()}<span>${MND_KORT[b.getMonth()]}</span>` : MND_KORT[b.getMonth()];
    return `<li class="vertrek${d._vroeg ? '' : ' aangekondigd'}"><span class="vdatum" aria-hidden="true">${datum}</span>`
      + `<span class="vlijf"><a class="vnaam" href="/${esc(d.u)}/">${esc(d.n)}</a>`
      + `<span class="vplaats"><span class="sr">${d._vroeg ? 'Opent' : 'Aangekondigd'} ${esc(d._tekst)}. </span>`
      + `${esc(d.g || d.p)}${d._vroeg ? '' : ' · aangekondigd, nog niet bevestigd'}</span></span></li>`;
  }
  const [j, m] = d.sinds.split('-');
  const wat = d.soort === 'heropend' ? 'Heropend' : 'Nieuw';
  return `<li class="pas"><p class="pasdatum"><b>${wat}</b> · ${MAANDEN[+m - 1]} ${j}</p>`
    + `<a class="pasnaam" href="/${esc(d.u)}/">${esc(d.n)}</a>`
    + `<p class="pasplaats">${esc(d.g || d.p)}</p>`
    + `<p class="pastekst">${esc(kortAf(d.k || eersteZin(d.i), 115))}</p></li>`;
}

/* Twee blokken naast elkaar: Pas open (sectie 'pasopen') en Binnenkort open
   (sectie 'binnenkort'). Elk toont er eerst een paar, met een knop voor de rest. */
function tekenKaartjes(sectie, pool, per) {
  if (!pool.length) return;
  const lijst = $(sectie + 'lijst');
  lijst.innerHTML = pool.slice(0, per).map(pasOpenKaart).join('');
  $(sectie).hidden = false;
  if (pool.length > per) {
    const knop = $(sectie + 'meer');
    $(sectie + 'aantal').textContent = sectie === 'pasopen' ? pool.length - per : pool.length;
    $(sectie + 'meerp').hidden = false;
    knop.addEventListener('click', () => {
      lijst.insertAdjacentHTML('beforeend', pool.slice(per).map(pasOpenKaart).join(''));
      knop.setAttribute('aria-expanded', 'true');
      $(sectie + 'meerp').hidden = true;
      const eerste = lijst.children[per] && lijst.children[per].querySelector('a');
      if (eerste) eerste.focus({preventScroll: true});
    });
  }
}

function tekenPasOpen(rij, komend) {
  tekenKaartjes('pasopen', pasOpenPool(rij), 4);
  /* eerst wat nog moet openen, de vroegste eerst; een opening die voorbij is maar
     nog niet bevestigd, komt achteraan */
  const komt = binnenkortPool(komend);
  tekenKaartjes('binnenkort', komt.filter(d => d._vroeg).concat(komt.filter(d => !d._vroeg)), 5);
}

/* De kaart van vandaag als bierkaart: nummer, naam, stippellijn, plaats, en
   eronder de soort en de korte tekst. Een foto staat klein rechts, bij elk café
   even groot, zodat de lijst één lijst blijft. Zelfde opbouw als start_statisch
   in cafepaginas.py. */
function bierkaartRegel(d, i) {
  return `<li class="bk${d.foto ? ' metfoto' : ''}"><a href="/${esc(d.u)}/">`
    + `<span class="bknr">${String(i + 1).padStart(2, '0')}</span>`
    + `<span class="bklijf"><span class="bkregel"><span class="bknaam">${esc(d.n)}</span>`
    + `<span class="bkstip" aria-hidden="true"></span><span class="bkplaats">${esc(d.g || d.p)}</span></span>`
    + `<span class="bktekst">${d.t ? `<span class="bksoort">${esc(d.t)}</span> ` : ''}`
    + `${esc(kortAf(d.k || eersteZin(d.i), 140))}</span></span>`
    + (d.foto ? `<img class="bkfoto" src="fotos/${esc(d.foto)}-klein.avif" alt="" width="88" height="88" loading="lazy" decoding="async">` : '')
    + '</a></li>';
}

function tekenOntdek(keuze) {
  $('ontdeklijst').innerHTML = keuze.map(bierkaartRegel).join('');
}

/* Op pad: het eerste artikel groot, de volgende twee compact. Zonder artikels
   (of zonder bestand) verdwijnt de rubriek; de link naar het overzicht blijft.
   De publicatie zet de kaarten al in de html (scripts/oppad_statisch.py); dan
   blijft het hierbij. */
function toonOpPad() {
  if ($('op-uitgelicht').children.length) return;
  OpPad.laad().then(artikels => {
    const rij = OpPad.ordenen(artikels);
    if (!rij.length) throw new Error('geen artikels');
    /* drie invalshoeken: het recentste, een seizoensartikel en een verrassend thema */
    const kies = OpPad.startselectie(artikels);
    const uit = $('op-uitgelicht');
    uit.innerHTML = OpPad.kaart(kies[0], 'groot', true);
    uit.removeAttribute('aria-busy');
    const meer = kies.slice(1);
    if (meer.length) {
      $('op-meer').innerHTML = meer.map(a => `<li>${OpPad.kaart(a, 'klein')}</li>`).join('');
      $('op-meer').hidden = false;
    }
  }).catch(err => {
    console.error('Op pad kreeg zijn artikels niet binnen:', err);
    $('oppad').hidden = true;
  });
}
toonOpPad();
function toon(start) {
  tekenRonde(start.ronde, start.ronderooster);
  tekenPasOpen(start.nieuw, start.binnenkort);
  const pool = ontdekPool(start.zaken || []);
  const perId = {};
  pool.forEach(d => { if (d.id) perId[d.id] = d; });
  const rooster = start.rooster && Array.isArray(start.rooster.rondes) && start.rooster.start ? start.rooster : null;
  const kiesNu = verder => {
    const k = rooster ? kiesRooster(rooster, perId, verder) : [];
    return k.length ? k : kies(pool, verder);
  };
  const lijst = $('ontdeklijst');
  lijst.removeAttribute('aria-busy');
  if (!pool.length) { $('ontdek').hidden = true; } else {
    tekenOntdek(kiesNu(0));
    const knop = $('ontdekmeer');
    if (pool.length > ZES) {
      let verder = 0;
      knop.hidden = false;
      knop.addEventListener('click', () => {
        verder++;
        tekenOntdek(kiesNu(verder));
        $('ontdekstatus').textContent = 'Zes andere cafés getoond.';
        lijst.classList.remove('vers');
        void lijst.offsetWidth;
        lijst.classList.add('vers');
        const kop = $('ontdekkop').getBoundingClientRect();
        if (kop.top < 0) $('ontdekkop').scrollIntoView({block: 'start', behavior: 'smooth'});
      });
    }
  }
  const prov = start.provincies || [];
  /* De publicatie zet de provincies al in de html, met een link naar hun eigen
     pagina (start_statisch in cafepaginas.py); dan blijft het daarbij. */
  if (prov.length && !$('provlijst').children.length) {
    $('provlijst').innerHTML = prov.map(([p, n]) =>
      `<li><a href="/lijst?p=${encodeURIComponent(p)}"><span>${esc(p)}</span>`
      + `<span class="stip" aria-hidden="true"></span><span class="n">${n.toLocaleString('nl-BE')}</span></a></li>`).join('');
    $('provincies').hidden = false;
  }
  if (start.aantal) {
    /* Wat er nu open is, wat als archief bewaard blijft en wat nog niet op de
       kaart staat, elk apart: één totaal laat raden wat er meetelt. */
    const nl = n => n.toLocaleString('nl-BE');
    const open = start.open != null ? start.open : start.aantal;
    const dicht = start.gesloten != null ? start.gesloten : start.aantal - open;
    let t = 'De gids telt ' + nl(open) + (open === 1 ? ' actueel café' : ' actuele cafés');
    if (dicht) t += ' en bewaart ' + nl(dicht) + ' gesloten ' + (dicht === 1 ? 'zaak' : 'zaken') + ' als archief';
    t += '.';
    if (start.zonder_ligging) {
      t += ' ' + nl(start.zonder_ligging) + (start.zonder_ligging === 1
        ? ' actuele zaak staat nog niet op de kaart.' : ' actuele zaken staan nog niet op de kaart.');
    }
    $('foot').textContent = t + ' Bijgewerkt ' + BIJGEWERKT + '.';
    $('toptelling').innerHTML = `<span>${nl(open)} cafés in de gids</span>`
      + (dicht ? `<span>${nl(dicht)} in het archief</span>` : '');
  }
}

/* Zonder start.json: hetzelfde opbouwen uit de volledige data. */
function terugval() {
  return Promise.all([
    fetch('data/zaken.json').then(r => r.json()),
    fetch('assets/ontdek.json').then(r => r.json()),
    fetch('assets/nieuwopen.json').then(r => r.json()).catch(() => ({}))
  ]).then(([data, ontdek, nieuwopen]) => {
    const tel = {};
    data.forEach(d => { if (d.s !== 'Gesloten') tel[d.p] = (tel[d.p] || 0) + 1; });
    const perId = {};
    data.forEach(d => { if (d.id) perId[d.id] = d; });
    return {
      nieuw: (nieuwopen.zaken || [])
        .filter(r => perId[r.id] && perId[r.id].s === 'Geverifieerd')
        .map(r => Object.assign({}, perId[r.id], {sinds: r.sinds, soort: r.soort}))
        .sort((x, y) => y.sinds.localeCompare(x.sinds)),
      binnenkort: data.filter(d => d.s === 'Te checken' && d.op)
        .sort((x, y) => x.op.localeCompare(y.op)),
      aantal: data.length,
      open: data.filter(d => d.s !== 'Gesloten').length,
      gesloten: data.filter(d => d.s === 'Gesloten').length,
      zonder_ligging: data.filter(d => d.s !== 'Gesloten' && !d.lat).length,
      provincies: Object.entries(tel).sort((a, b) => a[0].localeCompare(b[0], 'nl')),
      zaken: data.filter(d => (ontdek.ids || []).includes(d.id)
        || (d.s === 'Geverifieerd' && (d.i || '').split(/\s+/).filter(Boolean).length >= 100))
    };
  });
}

fetch('data/start.json')
  .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
  .catch(terugval)
  .then(toon)
  .catch(err => {
    console.error('De startpagina kreeg haar gegevens niet binnen:', err);
    $('ontdek').hidden = true;
  });

/* ---- delen ---------------------------------------------------------------
   Zoals op de pagina van een zaak: op de gsm de eigen deelknop van het toestel,
   op de computer een rij met WhatsApp, Facebook, e-mail en kopiëren. */
(function () {
  const knop = $('deel');
  const paneel = $('deelpaneel');
  const melding = $('gekopieerd');
  if (!knop || !paneel) return;
  const url = 'https://kroegenkaraf.be/';
  knop.addEventListener('click', async () => {
    if (navigator.share && matchMedia('(pointer: coarse)').matches) {
      try {
        await navigator.share({title: 'Kroeg & Karaf', text: knop.dataset.tekst, url});
        return;
      } catch (err) {
        if (err && err.name === 'AbortError') return;
      }
    }
    paneel.hidden = !paneel.hidden;
    knop.setAttribute('aria-expanded', paneel.hidden ? 'false' : 'true');
  });
  $('kopieer').addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(url);
      melding.textContent = 'Link gekopieerd';
    } catch (err) {
      window.prompt('Kopieer deze link:', url);
    }
    setTimeout(() => { melding.textContent = ''; }, 3000);
  });
})();

/* ---- de zoekzin -------------------------------------------------------------
   "Ik ben in [gemeente] en heb zin in [...]": zonder javascript gewoon een
   formulier naar /lijst?q=...&zin=... (de zin vertaalt gemeen.js naar kenmerken).
   Met javascript:
   - de laatst gekozen gemeente staat er de volgende keer weer (alleen in deze
     browser, localStorage);
   - Mijn plek vult de dichtste plaats uit de gids in. De ligging blijft in de
     browser; de plaatsen komen uit data/plaatsen.json, pas geladen als iemand ze
     nodig heeft;
   - "iets anders…" opent een tekstvak. Die vraag gaat naar de assistent op /vraag,
     doorgegeven via sessionStorage (zie ASSISTENT.md), niet via de link. */
(function () {
  const form = $('zin');
  if (!form) return;
  const gem = $('zin-g'), wat = $('zin-w'), anders = $('zinanders'), vrij = $('zin-v');
  const melding = $('zinmelding');
  const GEM_SLEUTEL = 'kk-gemeente';
  try { gem.value = localStorage.getItem(GEM_SLEUTEL) || ''; } catch (e) { /* geen opslag: niet erg */ }

  let plaatsen = null;
  const laadPlaatsen = () => plaatsen || (plaatsen = fetch('data/plaatsen.json')
    .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .catch(() => { plaatsen = null; return []; }));
  gem.addEventListener('focus', () => {
    laadPlaatsen().then(rij => {
      const lijst = $('zin-plaatsen');
      if (lijst.children.length || !rij.length) return;
      lijst.innerHTML = rij.map(([l]) => `<option value="${esc(l)}">`).join('');
    });
  }, {once: true});

  const toonAnders = () => {
    anders.hidden = wat.value !== 'anders';
    if (!anders.hidden) vrij.focus();
  };
  wat.addEventListener('change', toonAnders);
  toonAnders();

  const afstand = (a, b) => {
    const r = Math.PI / 180;
    const h = Math.sin((b[0] - a[0]) * r / 2) ** 2
      + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin((b[1] - a[1]) * r / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(h));
  };
  $('mijnplek').addEventListener('click', () => {
    const knop = $('mijnplek');
    if (!('geolocation' in navigator)) { melding.textContent = 'Deze browser kan je locatie niet doorgeven.'; return; }
    knop.setAttribute('aria-busy', 'true');
    melding.textContent = 'Even je plek zoeken…';
    navigator.geolocation.getCurrentPosition(pos => {
      const hier = [pos.coords.latitude, pos.coords.longitude];
      laadPlaatsen().then(rij => {
        knop.removeAttribute('aria-busy');
        let best = null, bestKm = Infinity;
        for (const [label, lat, lon] of rij) {
          const km = afstand(hier, [lat, lon]);
          if (km < bestKm) { best = label; bestKm = km; }
        }
        if (best) { gem.value = best; melding.textContent = ''; }
        else melding.textContent = 'Je plek kon niet aan een gemeente gekoppeld worden. Typ ze zelf in.';
      });
    }, err => {
      knop.removeAttribute('aria-busy');
      melding.textContent = err.code === 1
        ? 'Je locatie is niet gedeeld. Typ je gemeente in, of sta locatie toe voor deze site.'
        : 'Je locatie kon niet bepaald worden. Typ je gemeente in.';
    }, {enableHighAccuracy: false, timeout: 12000, maximumAge: 300000});
  });

  const naarAssistent = tekst => {
    try { sessionStorage.setItem('kk-vraag', JSON.stringify({v: tekst, t: Date.now()})); } catch (e) { /* dan een lege /vraag */ }
    location.href = '/vraag';
  };

  form.addEventListener('submit', e => {
    e.preventDefault();
    const g = gem.value.trim();
    try { if (g) localStorage.setItem(GEM_SLEUTEL, g); } catch (err) { /* niet erg */ }
    if (wat.value === 'anders') {
      const v = vrij.value.trim();
      if (!v) { melding.textContent = 'Typ eerst waar je zin in hebt.'; vrij.focus(); return; }
      naarAssistent(g && !v.toLowerCase().includes(g.toLowerCase()) ? `${v} in ${g}` : v);
      return;
    }
    const u = new URLSearchParams();
    if (g) u.set('q', g);
    if (wat.value) u.set('zin', wat.value);
    const s = u.toString();
    location.href = '/lijst' + (s ? '?' + s : '');
  });
})();
