/* De taal van de pagina. De Nederlandse pagina's zijn de bron; scripts/talen.py maakt
   bij de bouw de Franse en Engelse versies onder /fr/ en /en/ en zet daar vlak voor dit
   bestand het woordenboek in window.VERTALING en de plaatsnamen in window.PLAATSNAMEN
   (uit assets/vertalingen.json). Op een Nederlandse pagina zijn die leeg en geeft T()
   de tekst gewoon terug.

   T('{n} zaken', {n: 12})   de vertaling van een Nederlandse zin, met invulplaatsen
   TP('Laken (Brussel)')     een plaatsnaam in de taal van de pagina: Laeken (Bruxelles)
   taalPad('/lijst')         dezelfde pagina in de taal van de pagina: /fr/lijst
   nr(1234)                  een getal zoals de taal het schrijft

   Wat niet in het woordenboek staat, blijft Nederlands. Zo breekt een nieuwe zin nooit
   een pagina; talen.py meldt wel welke vaste teksten nog een vertaling missen. */

const TAAL = ((document.documentElement.lang || 'nl').slice(0, 2)).toLowerCase();
const TAAL_V = window.VERTALING || {};
const TAAL_P = window.PLAATSNAMEN || {};
const TAAL_LOCALE = {nl: 'nl-BE', fr: 'fr-BE', en: 'en-GB'}[TAAL] || 'nl-BE';

function T(nl, w) {
  let s = Object.prototype.hasOwnProperty.call(TAAL_V, nl) ? TAAL_V[nl] : nl;
  if (w) s = s.replace(/\{(\w+)\}/g, (m, k) => (k in w ? w[k] : m));
  return s;
}

/* Een plaats staat in de gids als "Deelgemeente (Hoofdgemeente)" of "Hoofdgemeente".
   Elk deel krijgt zijn eigen naam in de andere taal, als die bestaat. */
function TP(g) {
  if (!g || TAAL === 'nl') return g || '';
  return g.replace(/[^()]+/g, deel => {
    const t = deel.trim();
    return Object.prototype.hasOwnProperty.call(TAAL_P, t) ? deel.replace(t, TAAL_P[t]) : deel;
  });
}

const nr = n => Number(n).toLocaleString(TAAL_LOCALE);

/* Alleen de pagina's die al vertaald zijn, krijgen een taalvoorvoegsel. De rest
   (cafepagina's, gemeenten, artikels) bestaat voorlopig alleen in het Nederlands. */
const TAAL_PADEN = ['/', '/lijst', '/kaart'];
function taalPad(pad) {
  if (TAAL === 'nl') return pad;
  const m = /^(\/[^?#]*)(.*)$/.exec(pad);
  if (!m || !TAAL_PADEN.includes(m[1])) return pad;
  return '/' + TAAL + (m[1] === '/' ? '/' : m[1]) + m[2];
}

const TAAL_MAANDEN = {
  nl: ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus',
    'september', 'oktober', 'november', 'december'],
  fr: ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août',
    'septembre', 'octobre', 'novembre', 'décembre'],
  en: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
    'September', 'October', 'November', 'December']
};
const maandNaam = i => (TAAL_MAANDEN[TAAL] || TAAL_MAANDEN.nl)[i];

/* "2026-12-17" of "17 december 2026" (de vorm van BIJGEWERKT) in de taal van de pagina. */
function taalDatum(t) {
  let m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(t || '');
  if (m) return `${+m[3]} ${maandNaam(+m[2] - 1)} ${m[1]}`;
  m = /^(\d{1,2}) (\p{L}+) (\d{4})$/u.exec(t || '');
  const i = m ? TAAL_MAANDEN.nl.indexOf(m[2].toLowerCase()) : -1;
  return i >= 0 ? `${m[1]} ${maandNaam(i)} ${m[3]}` : (t || '');
}

/* De taalkiezer bovenaan neemt de zoekopdracht en de filters mee: wie in de Franse
   lijst op Mons filtert en naar NL schakelt, ziet dezelfde selectie. */
document.addEventListener('click', e => {
  const a = e.target.closest && e.target.closest('.talen a[hreflang]');
  if (!a) return;
  a.href = a.pathname + location.search + location.hash;
});
