/* De lijst. De zaken gegroepeerd per plaats; elke zaak linkt naar haar eigen
   pagina op /cafe/<plaats>/<naam>/. De zoekbalk, de filters en de chips komen
   uit filterbalk.js, het filteren zelf uit gemeen.js. */

let geladen = false;

/* Wie op naam zoekt, wil de zaak ook vinden als ze dicht is. Standaard blijven
   gesloten zaken buiten beeld, dus zeggen we hoeveel er dan wegvallen. */
function geslotenTreffers() {
  if (f.s !== '_open' || !f.q) return 0;
  return telMet({s: 'Gesloten'});
}
function geslotenMelding(n) {
  return (n === 1 ? T('Eén gesloten zaak past ook bij je zoekopdracht.')
      : T('{n} gesloten zaken passen ook bij je zoekopdracht.', {n: nr(n)})) + ' '
    + `<button type="button" class="linkknop" data-toongesloten>${n === 1 ? T('Toon ze') : T('Toon ze erbij')}</button>`;
}

function statusRegel(d) {
  if (d.s === 'Gesloten') return `<span class="zstatus dicht">${d.z ? esc(T('Gesloten sinds {d}', {d: d.z})) : T('Gesloten')}</span>`;
  const o = openingInfo(d);
  if (o) return `<span class="zstatus todo opent">${esc(o.label)}</span>`;
  if (d.s === 'Te checken') return `<span class="zstatus todo">${T('Status te bevestigen')}</span>`;
  return '';
}

/* Hoe vaak elk kenmerk voorkomt. In de lijst tonen we per zaak de drie
   zeldzaamste: "Aan het water" zegt meer over een café dan "Gezellig". */
const TAGTEL = {};
function telKenmerken() {
  DATA.forEach(d => d.tags.forEach(t => { TAGTEL[t] = (TAGTEL[t] || 0) + 1; }));
}
function kenmerken(d) {
  const kies = [...d.tags].sort((a, b) => (TAGTEL[a] || 0) - (TAGTEL[b] || 0)).slice(0, 3);
  const ts = d.tags.filter(t => kies.includes(t));
  return ts.length ? `<span class="ztags">${ts.map(x => esc(T(x))).join('<span class="sep" aria-hidden="true"> · </span>')}</span>` : '';
}

function rij(d) {
  const meta = [d.a ? esc(d.a) : `<span class="onbekend">${T('adres nog aan te vullen')}</span>`,
                d.t ? esc(T(d.t)) : ''].filter(Boolean).join('<span class="sep" aria-hidden="true"> · </span>');
  const binnen = `<span class="ztekst"><span class="znaam">${esc(d.n)}</span>`
    + `<span class="zmeta">${meta}</span>${kenmerken(d)}${statusRegel(d)}</span>`
    + (d.foto ? `<img class="zfoto" src="fotos/${esc(d.foto)}-klein.avif" alt="" width="64" height="64"`
      + ` loading="lazy" decoding="async">` : '');
  return `<li class="zaak${d.s === 'Gesloten' ? ' dicht' : ''}" data-i="${d._i}">`
    + (d.u ? `<a class="rij" href="/${esc(d.u)}/">${binnen}</a>` : `<div class="rij">${binnen}</div>`)
    + '</li>';
}

/* De plaatsnaam boven een groep linkt door. Heeft de hoofdgemeente een eigen
   pagina (GEMEENTEPAGINAS, door cafepaginas.py in lijst.html gezet), dan gaat
   de link daarheen; een deelgemeente springt naar haar kopje op die pagina,
   zoals de kruimel op een cafepagina. Zonder pagina filtert de link de lijst op
   die plaats. Staat de lijst al op die plaats gefilterd, dan is er geen link. */
const urlDeel = t => norm(t).replace(/&/g, ' en ').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'zaak';
const hoofdVan = g => ((g || '').match(/\(([^)]+)\)/) || [, g || ''])[1].trim();
const plaatsVan = g => (g || '').split(' (')[0].trim();
const OPENPLAATS = new Set();
function gemeenteLink(g) {
  if (!g) return '';
  const pagina = typeof GEMEENTEPAGINAS === 'object' && GEMEENTEPAGINAS
    ? GEMEENTEPAGINAS[sleutel(hoofdVan(g))] : '';
  const p = plaatsVan(g);
  if (pagina) {
    if (sleutel(p) === sleutel(hoofdVan(g))) return `/${pagina}/`;
    /* op de gemeentepagina staan gesloten zaken onder hun eigen kopjes */
    return `/${pagina}/#${OPENPLAATS.has(g) ? '' : 'gesloten-'}${urlDeel(p)}`;
  }
  if (f.q && (zoekNorm(f.q) === zoekNorm(p) || zoekNorm(f.q) === zoekNorm(TP(p)))) return '';
  return taalPad('/lijst') + '?q=' + encodeURIComponent(TP(p));
}
function plaatsNaam(g) {
  if (!g) return `<span class="pnaam">${T('Gemeente nog te bepalen')}</span>`;
  const u = gemeenteLink(g);
  const pagina = u && !u.startsWith(taalPad('/lijst'));
  /* De gemeentepagina's bestaan voorlopig alleen in het Nederlands; dat staat in de titel. */
  return u
    ? `<a class="pnaam" href="${esc(u)}"${pagina ? ` title="${esc(T('Alle cafés in {g}', {g: TP(hoofdVan(g))}))}"` : ''}>${esc(TP(g))}</a>`
    : `<span class="pnaam">${esc(TP(g))}</span>`;
}

/* ---- Staat uw stamcafé er niet in? --------------------------------------
   Het tipformulier onder de lijst (lijst.html, post naar worker/melding.js).
   Zonder javascript staat het gewoon open en post het de pagina. Hier klapt het
   pas open na een tik, of vanzelf als een zoekopdracht niets oplevert: dan staat
   de zoekterm al in het naamveld. Een gemeentepagina linkt naar
   /lijst?q=Haacht&gemeente=Haacht#tip; die gemeente lezen we meteen, want
   filterbalk.js herschrijft de url zonder parameters die het niet kent. */
const TIPGEMEENTE = new URLSearchParams(location.search).get('gemeente') || '';
const TIP = {form: document.querySelector('.tipform'), auto: ''};

function tipOpen(veld) {
  const form = TIP.form;
  if (!form || form.classList.contains('verstuurd')) return;
  form.classList.add('gekozen');
  form.querySelector('.tipopen').setAttribute('aria-expanded', 'true');
  if (veld) setTimeout(() => form.elements[veld].focus(), 50);
}

function tipBijResultaat(leeg, zoek) {
  const form = TIP.form;
  if (!form) return;
  const direct = leeg && !!zoek;
  $('tip').classList.toggle('direct', direct);
  form.elements.zoekterm.value = direct ? zoek : '';
  if (!direct) return;
  const naam = form.elements.zaak;
  if (!naam.value || naam.value === TIP.auto) { naam.value = zoek; TIP.auto = zoek; }
  tipOpen();
}

function startTip() {
  const form = TIP.form;
  if (!form) return;
  const status = form.querySelector('.meldstatus');
  form.classList.add('js');
  form.elements.t.value = String(Date.now());
  if (TIPGEMEENTE) form.elements.gemeente.value = TIPGEMEENTE;
  form.querySelector('.tipopen').addEventListener('click', () => tipOpen('zaak'));
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    status.classList.remove('fout');
    const knop = form.querySelector('.meldknop');
    knop.disabled = true;
    status.textContent = T('Even versturen…');
    try {
      const r = await fetch(form.action, {method: 'POST', body: new FormData(form),
                                          headers: {Accept: 'application/json'}});
      const j = await r.json();
      status.textContent = j.tekst;
      if (j.ok) { form.classList.add('verstuurd'); return; }
      status.classList.add('fout');
    } catch (err) {
      status.classList.add('fout');
      status.textContent = T('Versturen lukte niet. Probeer later opnieuw of mail ons op info@kroegenkaraf.be.');
    }
    knop.disabled = false;
  });
}
startTip();

/* Alle zaken in een keer tekenen legt een gsm seconden stil. Daarom eerst wat er in beeld
   past, en de rest in kleine stukken daarachter. Wie een plek verderop nodig heeft (een
   anker, terugkeren na een cafépagina), roept eerst tekenRest() op. */
const EERSTE = 40, STUK = 40;   /* zaken; een gemeente blijft altijd in een stuk */
let rest = [];
let ronde = 0;

function groepHtml(zaken) {
  const d = zaken[0];
  return `<section class="plaats"><h2 class="plaatskop">${plaatsNaam(d.g)}`
    + `<span class="pprov">${esc(T(d.p))}</span><span class="pn" aria-label="${telwoord(zaken.length)}">${zaken.length}</span></h2>`
    + `<ul class="zaken">${zaken.map(rij).join('')}</ul></section>`;
}
function volgendStuk(hoeveel) {
  let html = '', n = 0;
  while (rest.length && n < hoeveel) {
    const groep = rest.shift();
    html += groepHtml(groep);
    n += groep.length;
  }
  return html;
}
function tekenRest() {
  if (rest.length) $('list').insertAdjacentHTML('beforeend', volgendStuk(Infinity));
}
function tekenVerder(nr) {
  if (!rest.length) return;
  straks(() => {
    if (nr !== ronde) return;   /* intussen is er gezocht of gefilterd */
    $('list').insertAdjacentHTML('beforeend', volgendStuk(STUK));
    tekenVerder(nr);
  });
}

function render() {
  ronde++;
  rest = [];
  const res = selectie();
  const dicht = geslotenTreffers();
  const zoek = ruweQ.trim();
  $('aantal').innerHTML = `<b>${telwoord(res.length)}</b>`
    + (zoek ? ` ${T('voor')} <q>${esc(zoek)}</q>` : '')
    + (f.s === '_open' ? `<span class="stil">${T('zonder gesloten zaken')}</span>` : '');
  tekenBalk();
  const L = $('list');
  L.removeAttribute('aria-busy');
  if (!res.length) {
    const knoppen = [];
    if (filtersActief()) knoppen.push(`<button type="button" class="knop" data-wisfilters>${T('Wis filters')}</button>`);
    if (zoek) knoppen.push(`<button type="button" class="knop" data-wiszoek>${T('Wis zoekopdracht')}</button>`);
    L.innerHTML = `<div class="leeg"><p class="leegkop">${T('Niets gevonden.')}</p><p>`
      + (dicht ? geslotenMelding(dicht)
        : zoek && filtersActief() ? T('Geen zaak past bij deze zoekopdracht en deze filters samen.')
        : zoek ? T('Controleer de schrijfwijze of zoek op een gemeente. Staat de zaak er echt niet in? Geef ze hieronder door.')
        : T('Geen zaak past bij deze filters.'))
      + '</p>' + (knoppen.length ? `<p class="leegknoppen">${knoppen.join('')}</p>` : '') + '</div>';
    tipBijResultaat(!dicht && !filtersActief(), zoek);
    return;
  }
  tipBijResultaat(false, zoek);
  let groep = null;
  for (const d of res) {   /* DATA staat op provincie en gemeente, dus elke groep is aaneengesloten */
    const k = d.p + '|' + d.g;
    if (k !== groep) { rest.push([]); groep = k; }
    rest[rest.length - 1].push(d);
  }
  L.innerHTML = (dicht ? `<p class="melding">${geslotenMelding(dicht)}</p>` : '') + volgendStuk(EERSTE);
  tekenVerder(ronde);
}

/* ---- terugkeren op dezelfde plek ---------------------------------------- */

const PLEK = 'kk-lijst-plek';
function bewaarPlek() {
  try { sessionStorage.setItem(PLEK, JSON.stringify({u: location.search, y: scrollY})); } catch (e) {}
}
function herstelPlek() {
  let nav = '';
  try { nav = performance.getEntriesByType('navigation')[0].type; } catch (e) {}
  if (nav !== 'back_forward') return false;
  try {
    const p = JSON.parse(sessionStorage.getItem(PLEK) || 'null');
    if (p && p.u === location.search) { tekenRest(); scrollTo(0, p.y); return true; }
  } catch (e) {}
  return false;
}
if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
addEventListener('pagehide', bewaarPlek);

/* lijst.html#123 of #cafe/... wijst een zaak aan, bijvoorbeeld vanuit een oude
   link. Valt die buiten de filters, dan gaan die open. */
function naarAnker() {
  const h = decodeURIComponent(location.hash.slice(1));
  if (!h) return;
  const i = h.startsWith('cafe/') ? DATA.findIndex(d => d.u === h) : parseInt(h, 10);
  if (isNaN(i) || !DATA[i]) return;
  if (!match(DATA[i])) {
    wisAlles(); f.s = '';
    render();
  }
  tekenRest();
  const el = document.querySelector(`.zaak[data-i="${DATA[i]._i}"]`);
  if (!el) return;
  el.classList.add('gevonden');
  el.scrollIntoView({block: 'center'});
  setTimeout(() => el.classList.remove('gevonden'), 2600);
}
addEventListener('hashchange', naarAnker);

/* ---- laden ----------------------------------------------------------------- */

function laadfout() {
  $('aantal').textContent = T('De lijst kwam niet binnen.');
  $('list').removeAttribute('aria-busy');
  $('list').innerHTML = `<div class="leeg"><p class="leegkop">${T('De lijst kwam niet binnen.')}</p>`
    + `<p>${T('Controleer je verbinding en probeer het opnieuw.')}</p>`
    + `<p class="leegknoppen"><button type="button" class="knop" id="opnieuw">${T('Opnieuw proberen')}</button></p></div>`;
  $('opnieuw').addEventListener('click', () => {
    $('list').setAttribute('aria-busy', 'true');
    $('list').innerHTML = `<p class="laden">${T('De zaken worden geladen.')}</p>`;
    $('aantal').textContent = T('Zaken laden…');
    laadData(gereed, laadfout);
  });
}

function gereed() {
  if (geladen) return;
  geladen = true;
  telKenmerken();
  DATA.forEach(d => { if (d.g && d.s !== 'Gesloten') OPENPLAATS.add(d.g); });
  $('foot').textContent = T('De gids telt {n} zaken · bijgewerkt {d}', {n: nr(DATA.length), d: taalDatum(BIJGEWERKT)});
  FB.teken = render;
  FB.naZoeken = () => scrollTo({top: 0});
  startFilterbalk();
  render();
  if (location.hash === '#tip') {
    tekenRest();
    tipOpen(TIPGEMEENTE ? 'zaak' : '');
    $('tip').scrollIntoView({block: 'start'});
  } else if (location.hash) naarAnker();
  else herstelPlek();
}

laadData(gereed, laadfout);
