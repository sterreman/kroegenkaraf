/* De pagina /vraag: de assistent van Kroeg & Karaf (proefversie).
   Stuurt de vraag naar /api/vraag (worker/vraag.js) en toont de gekozen cafés.
   Je locatie wordt alleen gevraagd als je zelf op In mijn buurt drukt, en gaat
   alleen naar onze Worker om afstanden te berekenen. */
(function () {
  const form = document.getElementById('vraagform');
  const veld = document.getElementById('vraag');
  const knop = document.getElementById('vraagknop');
  const buurt = document.getElementById('buurtknop');
  const status = document.getElementById('vraagstatus');
  const uitkomst = document.getElementById('uitkomst');
  const antwoord = document.getElementById('antwoord');
  const lijst = document.getElementById('zaken');
  const gedeeldRegel = document.getElementById('gedeeld');
  const deelvak = document.getElementById('vraagdeel');
  let plek = null;
  let bezig = false;
  let laatste = null;   // de vraag en het antwoord die nu op het scherm staan, om te delen
  let bron = '';        // 'start' als de vraag uit het vraagvak op de startpagina komt

  const esc = s => String(s || '').replace(/[&<>"]/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const zegStatus = (t, fout) => { status.textContent = t || ''; status.classList.toggle('fout', !!fout); };

  buurt.addEventListener('click', () => {
    if (plek) {
      plek = null;
      buurt.setAttribute('aria-pressed', 'false');
      buurt.textContent = 'In mijn buurt';
      zegStatus('');
      return;
    }
    if (!navigator.geolocation) { zegStatus('Je browser kan je locatie niet doorgeven.', true); return; }
    zegStatus('Even je locatie zoeken...');
    navigator.geolocation.getCurrentPosition(p => {
      plek = { lat: Math.round(p.coords.latitude * 1000) / 1000, lon: Math.round(p.coords.longitude * 1000) / 1000 };
      buurt.setAttribute('aria-pressed', 'true');
      buurt.textContent = 'In mijn buurt: aan';
      zegStatus('Locatie aan. Typ wat je zoekt, of druk meteen op Vraag.');
      veld.required = false;
    }, () => zegStatus('Je locatie kon niet gebruikt worden. Noem dan een gemeente in je vraag.', true),
    { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 });
  });

  document.getElementById('voorbeelden').addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    veld.value = b.textContent.trim();
    form.requestSubmit();
  });

  // Enter verstuurt, Shift+Enter maakt een nieuwe regel
  veld.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  });

  form.addEventListener('submit', async e => {
    e.preventDefault();
    if (bezig) return;
    const vraag = veld.value.trim();
    if (!vraag && !plek) { zegStatus('Typ eerst een vraag, of zet In mijn buurt aan.', true); veld.focus(); return; }
    bezig = true;
    knop.disabled = true;
    const vanStart = bron; bron = '';   // alleen de eerste vraag na het doorgeven telt als van de startpagina
    zegStatus('De assistent bladert door de gids...');
    try {
      const r = await fetch('/api/vraag', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ vraag, ...(plek || {}), ...(vanStart ? { bron: vanStart } : {}) }),
      });
      const j = await r.json().catch(() => ({ ok: false, tekst: 'Er liep iets mis. Probeer het opnieuw.' }));
      if (!j.ok) { zegStatus(j.tekst || 'Er liep iets mis. Probeer het opnieuw.', true); return; }
      zegStatus('');
      toon(j, vraag);
    } catch {
      zegStatus('Geen verbinding met de gids. Probeer het opnieuw.', true);
    } finally {
      bezig = false;
      knop.disabled = false;
    }
  });

  function toon(j, vraag) {
    gedeeldRegel.hidden = !j.gedeeld;
    if (j.gedeeld) {
      const datum = j.d ? new Date(j.d + 'T12:00:00').toLocaleDateString('nl-BE', { day: 'numeric', month: 'long' }) : '';
      gedeeldRegel.textContent = `Gedeeld antwoord${datum ? ' van ' + datum : ''}. Stel gerust zelf een vraag.`;
    }
    antwoord.textContent = j.antwoord || '';
    uitkomst.classList.toggle('terugval', !!j.terugval);
    lijst.innerHTML = (j.zaken || []).map(z => {
      const meta = [z.g, z.t, typeof z.km === 'number' ? z.km.toLocaleString('nl-BE') + ' km' : '']
        .filter(Boolean).map(esc).join(' · ');
      return `<li><a class="vraagnaam" href="/${esc(z.u)}/">${esc(z.n)}</a>`
        + `<span class="vraagmeta">${meta}</span>`
        + (z.waarom ? `<p class="vraagwaarom">${esc(z.waarom)}</p>` : '') + '</li>';
    }).join('');
    uitkomst.hidden = false;
    // Delen: de link toont precies dit antwoord, zonder een nieuwe vraag aan de assistent.
    const id = j.deel || j.id;
    laatste = id && (j.zaken || []).length ? { id, vraag, zaken: j.zaken } : null;
    try {
      history.replaceState(null, '', laatste ? '/vraag?d=' + laatste.id : '/vraag');
    } catch (e) { /* niet erg */ }
    deelvak.hidden = !laatste;
    if (laatste && window.kkDelen) kkDelen(deelvak, deelGegevens);
    if (!j.gedeeld) uitkomst.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function deelGegevens() {
    const namen = laatste.zaken.slice(0, 3).map(z => z.n);
    const lijstje = namen.length > 1 ? namen.slice(0, -1).join(', ') + ' en ' + namen[namen.length - 1] : namen[0];
    return {
      tekst: (laatste.vraag ? `\u201c${laatste.vraag}\u201d: ` : '') + `Kroeg & Karaf raadt ${lijstje} aan.`,
      url: 'https://kroegenkaraf.be/vraag?d=' + laatste.id,
      onderwerp: laatste.vraag || 'Een tip van Kroeg & Karaf',
    };
  }

  /* Een vraag uit het vraagvak op de startpagina. Die geeft ze door via
     sessionStorage, niet via de link: zo staat de vraag niet in het adres of de
     geschiedenis, en kan niemand een link maken die vanzelf een vraag stelt.
     sessionStorage is per site en per tabblad, dus alleen onze eigen pagina's
     kunnen hier iets zetten. We lezen het één keer en wissen het meteen. */
  function vraagVanStart() {
    let door = null;
    try {
      door = JSON.parse(sessionStorage.getItem('kk-vraag') || 'null');
      sessionStorage.removeItem('kk-vraag');
    } catch (e) { return false; }
    if (!door || typeof door.v !== 'string' || !door.v.trim()) return false;
    if (!(Date.now() - Number(door.t) < 60000)) return false;   // alleen vlak na het doorgeven
    veld.value = door.v.trim().slice(0, 300);
    bron = 'start';
    form.requestSubmit();
    return true;
  }

  // Een gedeelde link (/vraag?d=...): het bewaarde antwoord tonen.
  const id = new URLSearchParams(location.search).get('d');
  if (!id) vraagVanStart();
  if (id) {
    fetch('/api/vraag?d=' + encodeURIComponent(id), { headers: { Accept: 'application/json' } })
      .then(r => r.json())
      .then(j => {
        if (!j.ok) { zegStatus(j.tekst || 'Deze gedeelde link werkt niet meer.', true); return; }
        veld.value = j.v || '';
        toon({ ...j, id }, j.v || '');
      })
      .catch(() => zegStatus('Het gedeelde antwoord kon niet geladen worden.', true));
  }
})();
