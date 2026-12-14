/* De pagina Voor cafés: het formulier voor uitbaters (post naar worker/melding.js,
   soort=uitbater). Zonder javascript post het gewoon de pagina. Met javascript
   verstuurt het op de achtergrond en toont het het antwoord ter plekke; het
   datumveld staat er alleen bij een opening. */
(function () {
  const form = document.querySelector('.uitbaterform');
  if (!form) return;
  const status = form.querySelector('.meldstatus');
  const knop = form.querySelector('.meldknop');
  const datum = form.querySelector('.alleenopening');
  form.classList.add('js');
  form.elements.t.value = String(Date.now());

  const toonDatum = () => { datum.hidden = form.elements.wat.value !== 'opening'; };
  form.addEventListener('change', e => { if (e.target.name === 'wat') toonDatum(); });
  toonDatum();

  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    status.classList.remove('fout');
    knop.disabled = true;
    status.textContent = 'Even versturen…';
    try {
      const r = await fetch(form.action, { method: 'POST', body: new FormData(form),
                                           headers: { Accept: 'application/json' } });
      const j = await r.json();
      status.textContent = j.tekst;
      if (j.ok) { form.classList.add('verstuurd'); return; }
      status.classList.add('fout');
    } catch (err) {
      status.classList.add('fout');
      status.textContent = 'Versturen lukte niet. Probeer later opnieuw of mail naar info@kroegenkaraf.be.';
    }
    knop.disabled = false;
  });
})();
