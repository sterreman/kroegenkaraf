/* Mijn cafés: de knoppen Geweest en Wil ik naartoe op een cafépagina. Alleen voor wie
   aangemeld is op /mijn (de cookie kkmijn); voor anderen doet dit script niets. */
(function () {
  const zaak = document.querySelector('article.zaak[data-id]');
  if (!zaak || !zaak.dataset.id || !/(?:^|;\s*)kkmijn=1/.test(document.cookie)) return;
  const {id, naam, gemeente, url} = zaak.dataset;
  const blok = document.createElement('div');
  blok.className = 'mijnknoppen';
  blok.innerHTML = '<button type="button" data-lijst="geweest" aria-pressed="false">Hier ben ik geweest</button>'
    + '<button type="button" data-lijst="wil" aria-pressed="false">Hier wil ik naartoe</button>'
    + '<p><a href="/mijn">Mijn cafés</a><span role="status"></span></p>';
  const status = blok.querySelector('[role=status]');
  const knoppen = [...blok.querySelectorAll('button')];
  const toon = z => knoppen.forEach(k => k.setAttribute('aria-pressed', z && z[k.dataset.lijst] ? 'true' : 'false'));

  fetch('/api/mijn').then(r => r.json()).then(j => {
    if (!j.ok) return;
    toon(j.zaken[id]);
    const plek = zaak.querySelector('.praktisch');
    if (plek) plek.append(blok);
  }).catch(() => {});

  knoppen.forEach(k => k.addEventListener('click', async () => {
    knoppen.forEach(x => { x.disabled = true; });
    status.textContent = '';
    try {
      const r = await fetch('/api/mijn/zet', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({id, lijst: k.dataset.lijst, aan: k.getAttribute('aria-pressed') !== 'true',
                              n: naam, g: gemeente, u: url})});
      const j = await r.json();
      if (j.ok) toon(j.zaak); else status.textContent = j.tekst;
    } catch (err) {
      status.textContent = 'Bewaren lukte niet. Probeer opnieuw.';
    }
    knoppen.forEach(x => { x.disabled = false; });
  }));
})();
