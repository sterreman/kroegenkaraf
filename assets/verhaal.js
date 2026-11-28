/* Delen op de verhaalpagina's (herfstwandelingen, Decap-orgels). Zelfde gedrag
   als op een cafépagina: op de gsm de eigen deelknop van het toestel, op een
   computer klapt een rij open met WhatsApp, Facebook, e-mail en kopiëren.
   Zonder javascript blijven de links in de rij gewoon werken. */
(function () {
  const canon = document.querySelector('link[rel=canonical]');
  const url = canon ? canon.href : location.href;

  document.querySelectorAll('.deelknop').forEach((knop) => {
    const paneel = document.getElementById(knop.getAttribute('aria-controls'));
    knop.addEventListener('click', async () => {
      const aanraak = matchMedia('(pointer: coarse)').matches;
      if (navigator.share && aanraak) {
        try {
          await navigator.share({title: document.title, text: knop.dataset.tekst, url});
          return;
        } catch (err) {
          if (err && err.name === 'AbortError') return;
        }
      }
      if (!paneel) return;
      paneel.hidden = !paneel.hidden;
      knop.setAttribute('aria-expanded', paneel.hidden ? 'false' : 'true');
    });
  });

  document.querySelectorAll('.kopieer').forEach((b) => {
    const melding = b.parentElement.querySelector('.gekopieerd');
    b.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(url);
        if (melding) melding.textContent = 'Link gekopieerd';
      } catch (err) {
        window.prompt('Kopieer deze link:', url);
      }
      setTimeout(() => { if (melding) melding.textContent = ''; }, 3000);
    });
  });
})();

/* Luisteren: de speler van Spotify laadt pas na een klik, zodat de pagina zelf
   geen verbinding met Spotify maakt en er zonder klik geen cookies van Spotify
   komen. Zonder javascript blijft de link naar Spotify werken. */
(function () {
  document.querySelectorAll('.luister[data-spotify]').forEach((blok) => {
    const knop = blok.querySelector('.luisterknop');
    if (!knop) return;
    knop.addEventListener('click', () => {
      const id = blok.dataset.spotify;
      if (!/^[A-Za-z0-9]{22}$/.test(id)) return;
      const speler = document.createElement('iframe');
      speler.src = 'https://open.spotify.com/embed/track/' + id;
      speler.title = 'Spotify-speler: ' + (blok.querySelector('.luistertitel') || {}).textContent;
      speler.width = '100%';
      speler.height = '152';
      speler.loading = 'lazy';
      speler.allow = 'autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture';
      speler.className = 'luisterspeler';
      knop.replaceWith(speler);
      const uitleg = blok.querySelector('.luisteruitleg');
      if (uitleg) uitleg.remove();
    });
  });
})();
