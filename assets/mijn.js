/* De pagina /mijn: aanmelden, je twee lijsten, een kaart en een zoekveld om cafés aan te
   duiden. De lijst zelf staat op de server (worker/mijn.js). */
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g,
    c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const norm = s => (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f'’‘`´]/g, '')
    .replace(/[^a-z0-9]+/g, ' ').trim();
  const zeg = t => { $('status').textContent = t || ''; };
  const datum = d => new Date(d + 'T12:00:00').toLocaleDateString('nl-BE', {day: 'numeric', month: 'long', year: 'numeric'});
  const open = {};   /* notities die je aan het schrijven bent: id -> tekst */
  let mijn = {}, gids = new Map(), kaart = null, laag = null;

  async function api(pad, data) {
    const r = await fetch('/api/mijn' + pad, data === undefined ? {} : {method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
    return r.json();
  }

  /* Gegevens uit de gids gaan voor; staat een zaak er niet meer in, dan wat we bewaarden. */
  const zaak = id => gids.get(id) || {id, n: (mijn[id] || {}).n || id, g: (mijn[id] || {}).g, p: 'Niet meer in de gids'};

  /* soort is leeg bij de zoekresultaten: daar geen datum en notitie. */
  function rij(z, soort) {
    const m = mijn[z.id] || {};
    const naam = z.u ? `<a href="/${esc(z.u)}/">${esc(z.n)}</a>` : `<b>${esc(z.n)}</b>`;
    const sub = [z.g, z.s === 'Gesloten' ? 'intussen gesloten' : ''].filter(Boolean).join(' · ');
    const knop = (l, t) => `<button type="button" data-id="${esc(z.id)}" data-lijst="${l}" aria-pressed="${!!m[l]}"`
      + ` aria-label="${t}: ${esc(z.n)}">${t}</button>`;
    const bezig = soort && z.id in open;
    const extra = soort ? `<small>Toegevoegd op ${datum(m[soort])}</small>`
      + (m.notitie && !bezig ? `<span class="notitie">${esc(m.notitie)}</span>` : '') : '';
    const schrijf = soort && !bezig ? `<button type="button" data-schrijf="${esc(z.id)}"`
      + ` aria-label="Notitie bij ${esc(z.n)}">${m.notitie ? 'Notitie aanpassen' : 'Notitie'}</button>` : '';
    const form = bezig ? `<form data-notitie="${esc(z.id)}"><textarea rows="3" maxlength="2000"`
      + ` aria-label="Notitie bij ${esc(z.n)}">${esc(open[z.id])}</textarea><span class="knoppen">`
      + '<button type="submit">Bewaar</button><button type="button" data-annuleer>Annuleer</button></span></form>' : '';
    return `<li><span class="wie">${naam}<small>${esc(sub)}</small>${extra}</span>`
      + `<span class="knoppen">${schrijf}${knop('geweest', 'Geweest')}${knop('wil', 'Wil ik')}</span>${form}</li>`;
  }

  const op = (a, b) => (a || '').localeCompare(b || '', 'nl', {sensitivity: 'base'});

  function lijst(soort) {
    const zaken = Object.keys(mijn).filter(id => mijn[id][soort]).map(zaak)
      .sort((a, b) => op(a.p, b.p) || op(a.g, b.g) || op(a.n, b.n));
    const per = new Map();
    zaken.forEach(z => per.set(z.p, [...(per.get(z.p) || []), z]));
    const inGids = p => [...gids.values()].filter(z => z.p === p && z.s !== 'Gesloten').length;
    $(soort).innerHTML = zaken.length ? [...per].map(([p, zs]) => {
      const nogOpen = zs.filter(z => z.s !== 'Gesloten').length, totaal = inGids(p);
      const teller = soort === 'geweest' && totaal ? ` (${nogOpen} van de ${totaal} open cafés)` : ` (${zs.length})`;
      return `<h3>${esc(p)}${teller}</h3><ul class="mijnlijst">${zs.map(z => rij(z, soort)).join('')}</ul>`;
    }).join('') : '<p>Nog niets aangeduid.</p>';
    return zaken;
  }

  function zoek() {
    const w = norm($('zoek').value).split(' ').filter(Boolean);
    const t = w.join('').length < 2 ? [] : [...gids.values()].filter(z => w.every(x => z._k.includes(x)))
      .sort((a, b) => op(a.n, b.n));
    $('treffers').innerHTML = t.slice(0, 20).map(z => rij(z)).join('')
      + (t.length > 20 ? `<li>Nog ${t.length - 20} andere. Typ iets meer.</li>` : '')
      + (w.join('').length >= 2 && !t.length ? '<li>Niets gevonden.</li>' : '');
  }

  function teken(passend) {
    const wil = lijst('wil'), geweest = lijst('geweest');
    $('telling').textContent = `${geweest.length} bezocht, ${wil.length} op je verlanglijst`;
    zoek();
    if (!window.L) return;
    if (!kaart) {
      kaart = L.map('mijnkaart', {center: [50.7, 4.5], zoom: 8, scrollWheelZoom: false});
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}).addTo(kaart);
      laag = L.featureGroup().addTo(kaart);
    }
    laag.clearLayers();
    [[geweest, '#132738'], [wil, '#cf4521']].forEach(([zs, kleur]) => zs.filter(z => z.lat).forEach(z =>
      L.circleMarker([z.lat, z.lon], {radius: 8, weight: 2, color: '#fff', fillColor: kleur, fillOpacity: 1})
        .bindPopup(z.u ? `<a href="/${esc(z.u)}/">${esc(z.n)}</a><br>${esc(z.g)}` : esc(z.n)).addTo(laag)));
    if (passend && laag.getLayers().length) kaart.fitBounds(laag.getBounds(), {padding: [30, 30], maxZoom: 14});
  }

  async function start() {
    const code = (/[#&]code=([A-Z0-9-]+)/i.exec(location.hash) || [])[1];
    if (code) {
      history.replaceState(null, '', location.pathname);
      const r = await api('/bevestig', {code});
      if (!r.ok) { $('aanmelden').hidden = false; zeg(r.tekst); return; }
    }
    const r = await api('');
    if (!r.ok) { $('aanmelden').hidden = false; zeg(''); return; }
    mijn = r.zaken;
    const data = await (await fetch('/data/zaken.json')).json();
    data.forEach(z => { if (z.id) { z._k = norm(z.n + ' ' + (z.g || '')); gids.set(z.id, z); } });
    $('aanmelden').hidden = true;
    $('binnen').hidden = false;
    zeg('');
    teken(true);
  }
  const begin = () => start().catch(() => zeg('Laden lukte niet. Ben je online? Probeer het opnieuw.'));

  $('stuurcode').addEventListener('click', async ev => {
    ev.target.disabled = true;
    try { zeg((await api('/aanmelden', {})).tekst); } catch (err) { zeg('Versturen lukte niet.'); }
    ev.target.disabled = false;
  });
  $('codeform').addEventListener('submit', async ev => {
    ev.preventDefault();
    try {
      const r = await api('/bevestig', {code: $('code').value});
      if (r.ok) begin(); else zeg(r.tekst);
    } catch (err) { zeg('Aanmelden lukte niet. Probeer opnieuw.'); }
  });
  let wacht;
  $('zoek').addEventListener('input', () => { clearTimeout(wacht); wacht = setTimeout(zoek, 120); });
  $('binnen').addEventListener('click', async ev => {
    const k = ev.target.closest('button[data-lijst]');
    if (!k) return;
    const {id, lijst: l} = k.dataset, z = zaak(id);
    k.disabled = true;
    try {
      const r = await api('/zet', {id, lijst: l, aan: k.getAttribute('aria-pressed') !== 'true', n: z.n, g: z.g, u: z.u});
      if (!r.ok) { zeg(r.tekst); k.disabled = false; return; }
      if (r.zaak.geweest || r.zaak.wil || r.zaak.notitie) mijn[id] = {...mijn[id], n: z.n, g: z.g, ...r.zaak}; else delete mijn[id];
      zeg('');
      teken(false);
      const terug = document.querySelector(`button[data-id="${id}"][data-lijst="${l}"]`);
      if (terug) terug.focus({preventScroll: true});
    } catch (err) { zeg('Bewaren lukte niet. Probeer opnieuw.'); k.disabled = false; }
  });
  /* ---- notities ---- */
  $('binnen').addEventListener('click', ev => {
    const s = ev.target.closest('[data-schrijf]'), weg = ev.target.closest('[data-annuleer]');
    if (!s && !weg) return;
    const sectie = ev.target.closest('section');
    const id = s ? s.dataset.schrijf : weg.closest('form').dataset.notitie;
    if (s) open[id] = (mijn[id] || {}).notitie || ''; else delete open[id];
    teken(false);
    const doel = sectie.querySelector(s ? `form[data-notitie="${id}"] textarea` : `[data-schrijf="${id}"]`);
    if (doel) doel.focus();
  });
  $('binnen').addEventListener('input', ev => {
    const f = ev.target.closest('form[data-notitie]');
    if (f) open[f.dataset.notitie] = ev.target.value;
  });
  $('binnen').addEventListener('submit', async ev => {
    const f = ev.target.closest('form[data-notitie]');
    if (!f) return;
    ev.preventDefault();
    const id = f.dataset.notitie, knop = f.querySelector('[type=submit]');
    knop.disabled = true;
    try {
      const r = await api('/notitie', {id, notitie: f.querySelector('textarea').value});
      if (!r.ok) { zeg(r.tekst); knop.disabled = false; return; }
      mijn[id].notitie = r.notitie;
      delete open[id];
      zeg('');
      teken(false);
    } catch (err) { zeg('Bewaren lukte niet. Probeer opnieuw.'); knop.disabled = false; }
  });
  $('download').addEventListener('click', () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(mijn, null, 1)], {type: 'application/json'}));
    a.download = 'mijn-cafes.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
  $('afmelden').addEventListener('click', async () => {
    try { await api('/afmelden', {}); location.reload(); } catch (err) { zeg('Afmelden lukte niet.'); }
  });
  begin();
})();
