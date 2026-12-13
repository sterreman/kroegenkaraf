/* Een deelknop voor een uitslag: op /vraag (de assistent) en op /afspreken.
   Zoals op de pagina van een zaak: op de gsm opent "Delen" meteen de eigen
   deelknop van het toestel (WhatsApp, Messenger en wat er nog op staat); op een
   computer klapt een rij open met WhatsApp, Facebook, e-mail en kopiëren.

   Gebruik: kkDelen(houder, () => ({ tekst, url, onderwerp }))
   De functie wordt pas bij het klikken opgeroepen, zodat de tekst en de link
   altijd bij de uitslag horen die op dat moment op het scherm staat. */
window.kkDelen = function (houder, haal) {
  const ICOON = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="18" cy="5" r="2.6"/>'
    + '<circle cx="6" cy="12" r="2.6"/><circle cx="18" cy="19" r="2.6"/>'
    + '<path d="m8.3 13.3 7.4 4.4M15.7 6.3l-7.4 4.4"/></svg>';
  const id = 'deel' + Math.random().toString(36).slice(2, 8);
  houder.classList.add('kkdeel');
  houder.innerHTML = `<button type="button" class="kkdeelknop" aria-expanded="false" aria-controls="${id}">${ICOON}Delen</button>`
    + `<div class="kkdeelpaneel" id="${id}" hidden>`
    + '<a class="wa" target="_blank" rel="noopener">WhatsApp</a>'
    + '<a class="fb" target="_blank" rel="noopener">Facebook</a>'
    + '<a class="mail">E-mail</a>'
    + '<button type="button" class="kopieer">Kopieer</button>'
    + '<span class="gekopieerd" role="status"></span></div>';
  const knop = houder.querySelector('.kkdeelknop');
  const paneel = houder.querySelector('.kkdeelpaneel');
  const melding = houder.querySelector('.gekopieerd');
  const aanraak = () => matchMedia('(pointer: coarse)').matches;

  function zet() {
    const d = haal();
    houder.querySelector('.wa').href = 'https://wa.me/?text=' + encodeURIComponent(d.tekst + ' ' + d.url);
    houder.querySelector('.fb').href = 'https://www.facebook.com/sharer/sharer.php?u=' + encodeURIComponent(d.url);
    houder.querySelector('.mail').href = 'mailto:?subject=' + encodeURIComponent(d.onderwerp || 'Kroeg & Karaf')
      + '&body=' + encodeURIComponent(d.tekst + '\n' + d.url);
    return d;
  }

  knop.addEventListener('click', async () => {
    const d = zet();
    if (navigator.share && aanraak()) {
      try {
        await navigator.share({ title: d.onderwerp || 'Kroeg & Karaf', text: d.tekst, url: d.url });
        return;
      } catch (err) {
        if (err && err.name === 'AbortError') return;   // zelf geannuleerd
      }
    }
    paneel.hidden = !paneel.hidden;
    knop.setAttribute('aria-expanded', paneel.hidden ? 'false' : 'true');
  });

  houder.querySelector('.kopieer').addEventListener('click', async () => {
    const d = zet();
    const wat = d.tekst + ' ' + d.url;
    try {
      await navigator.clipboard.writeText(wat);
      melding.textContent = 'Gekopieerd';
    } catch (err) {
      window.prompt('Kopieer dit:', wat);
    }
    setTimeout(() => { melding.textContent = ''; }, 3000);
  });
};
