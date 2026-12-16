# De assistent op /vraag (proefversie, december 2026)

Een bezoeker typt in gewone woorden waar hij zin in heeft ("een bruin café met biljart
in Gent") en krijgt een handvol cafés uit de gids, met per café een korte uitleg.

De pagina staat op `kroegenkaraf.be/vraag`. Zolang het een proefversie is, staat ze niet
in het menu, niet in de sitemap en niet in zoekmachines (`noindex`). Wie de link kent,
kan ze gebruiken.

## Hoe het werkt

1. **Voorselectie, zonder AI** (`worker/vraag.js`). De Worker leest `/data/zaken.json`,
   dezelfde data als de lijst, en houdt alleen **geverifieerde** zaken over. Zomer- en
   winterbars buiten hun seizoen vallen weg. Uit de vraag haalt hij plaatsnamen (gemeenten,
   deelgemeenten, provincies, een paar streken zoals Pajottenland of Westhoek, "aan zee",
   ook Franse namen zoals Namur of Mons), kenmerken (de tags en soorten) en gewone woorden
   die in de Info-tekst kunnen staan. Met **In mijn buurt** telt de afstand. Er blijven
   hoogstens 30 kandidaten over. Bij gelijke punten gaan rijkere fiches (langere Info)
   voor, niet het alfabet. Staat er geen plaats in de vraag, dan neemt de Worker de best
   passende zaken om beurten per provincie, zodat de 30 over het hele land gespreid zijn,
   en vraagt hij Gemini om in de inleiding voor te stellen een gemeente te noemen.
2. **Gemini kiest.** Alleen die 30 kandidaten gaan naar Gemini, samen met de
   redactieregels van de gids (niets verzinnen, geen "gezellig", geen openingsuren,
   prijzen of evenementen, geen gedachtestreepjes). Gemini antwoordt met nummers uit de
   kandidatenlijst. Een nummer dat er niet in stond, gooit de Worker weg. **De assistent
   kan dus geen café verzinnen, alleen kiezen.**
3. **Terugval.** Is er geen sleutel, is de daglimiet op of faalt Gemini, dan toont de
   pagina de beste treffers uit de voorselectie met hun Kort-tekst. De pagina werkt dus
   altijd.

Hoe beter de tags en de Kort- en Info-teksten, hoe beter de antwoorden. Een gemeente met
weinig of dunne fiches geeft dunne antwoorden.

## Kosten: nul, met een harde grens

Gemini wordt betaald met het maandelijkse Google Cloud-tegoed van het Google AI
Pro-abonnement. De Worker zelf valt binnen het gratis plan van Cloudflare.

Om nooit boven het tegoed te gaan, telt de Worker zelf (in `wrangler.jsonc`):

| Instelling | Standaard | Betekenis |
|---|---|---|
| `VRAGEN_PER_DAG` | 50 | hoogstens zoveel vragen per dag naar Gemini, voor iedereen samen |
| `VRAGEN_PER_BEZOEKER` | 10 | per bezoeker per dag |
| ratelimit `VRAAG_IP` | 6 per minuut | tegen bestoken |

De teller is een Durable Object (`Teller` in `worker/vraag.js`). Dat is een echte harde
grens, geen schatting. Cloudflare maakt hem zelf aan bij de eerste deploy; er is niets
voor in te stellen. Alleen vragen die echt naar Gemini gaan tellen mee. Is de limiet op,
dan schakelt de pagina over op de terugval.

50 vragen per dag is hoogstens zo'n 1.500 per maand. Kijk na een week in Google AI
Studio hoeveel van het tegoed er gebruikt is, en pas de limiet dan aan.

## Eenmalig instellen

1. **Tegoed claimen en een sleutel maken.** Ga naar [Google AI Studio](https://aistudio.google.com)
   met het Google-account van het AI Pro-abonnement. Claim daar de maandelijkse Google
   Cloud-credits (dat vraagt een gekoppeld betaalaccount) en maak een API-sleutel
   (*Get API key*) in hetzelfde project.
2. **Een budgetwaarschuwing zetten** (extra veiligheid). Google Cloud Console, Billing,
   Budgets & alerts: een budget van 10 euro met een mail bij 50, 90 en 100 procent. Dat
   legt niets stil, het waarschuwt alleen. De echte grens zit in de Worker.
3. **De sleutel aan de Worker geven.** Cloudflare, Workers & Pages, `kroegenkaraf`,
   Settings, Variables and Secrets, Add: type **Secret**, naam `GEMINI_API_KEY`, waarde de
   sleutel. Of in een terminal: `npx wrangler secret put GEMINI_API_KEY`.
   De sleutel staat dus nooit in de repo.
4. **De pull request mergen.** Bij de volgende publicatie staat `/vraag` online.

De volgorde van 3 en 4 maakt niet uit. Zonder sleutel werkt de pagina in terugvalstand.

## Aanpassen

- **Model**: `GEMINI_MODEL` in `wrangler.jsonc` (standaard `gemini-3.6-flash`).
- **Denkwerk**: `GEMINI_DENKEN` (standaard `low`, dat is snel en goedkoop). Leeg laten
  schakelt de instelling uit, mocht een ander model ze niet kennen.
- **Toon en regels**: de constante `REGELS` in `worker/vraag.js`.
- **Streken en Franse namen**: `STREKEN` en `EXONIEMEN` in `worker/vraag.js`.
- **Woorden die op een tag wijzen**: `KENMERKEN` in `worker/vraag.js`.

## Als het niet werkt

Zegt de pagina telkens "De assistent gaf even geen antwoord", dan faalt de aanroep naar
Gemini. De reden staat in Cloudflare, Workers & Pages, `kroegenkaraf`, Logs (zoek op
`gemini faalde`). Meestal is het een verkeerde sleutel, een model dat niet bestaat of
tegoed dat niet geclaimd is.

## Het vragenlog en de dagmail

Elke vraag komt anoniem in een log, in hetzelfde Durable Object als de teller (exemplaar
`log`): de tekst, het tijdstip, of In mijn buurt aan stond (ja of nee, geen locatie),
wat de assistent in de vraag herkende (plaats, kenmerk, soort, woorden, aantal kandidaten),
zijn inleidende zin, de uitkomst en de namen van de getoonde cafés. Geen IP-adres. Na 30 dagen wordt alles
gewist (`LOG_DAGEN` in `worker/vraag.js`).

Elke ochtend om 6.00 UTC (7.00 in de winter, 8.00 in de zomer) mailt de Worker het
overzicht van de vorige dag naar `MELDING_AAN`, hetzelfde adres als de meldingen. Waren
er geen vragen, dan komt er geen mail. Per vraag staan er de letterlijke vraag (tussen
aanhalingstekens), wat herkend werd, de inleidende zin en de getoonde cafés. De uitkomst
per vraag is een van:

- `AI`: Gemini koos de cafés
- `vangnet`: Gemini koos niets, de Worker toonde cafés die aan een deel van de vraag voldoen
- `vroeg naar plaats`: de vraag had geen plaats en geen kenmerk
- `niets gevonden`: geen enkel café paste
- `zonder AI (...)`: terugval, met de reden (daglimiet, limiet bezoeker, Gemini faalde, ...)

Veel `niets gevonden` of `vroeg naar plaats` voor dezelfde soort vraag: dan ontbreekt er
iets in `STREKEN`, `EXONIEMEN` of `KENMERKEN`, of zijn de fiches in die buurt te dun.

## Delen

Na een antwoord met cafés verschijnt de knop **Delen** (`assets/delen.js`, ook gebruikt op
/afspreken). Het antwoord zit dan als momentopname in het log (`s:<id>`, 30 dagen) en de
link `kroegenkaraf.be/vraag?d=<id>` toont precies dat antwoord, zonder nieuwe vraag aan
Gemini. Afstanden van In mijn buurt worden niet mee bewaard. De Worker zet de vraag in de
titel en de linkvoorvertoning (`vraagPagina`, daarom staat `/vraag` in `run_worker_first`).

## Privacy

Voor de tellers bewaart de Worker alleen een hash van het IP-adres met een daggebonden
zout, en elke dag wordt alles gewist. Het vragenlog bewaart geen IP-adres en geen locatie. De vraag
en de kandidaten gaan naar Google (betaalde dienst, niet gebruikt om hun modellen te
trainen). De locatie van In mijn buurt gaat afgerond naar de Worker en niet naar Google.
Zie de sectie Vragen aan de assistent in `privacy.html`.

## Van proefversie naar echt

Als de antwoorden goed genoeg zijn: de `noindex` uit `vraag.html` halen, de pagina in de
sitemap zetten (`scripts/cafepaginas.py`) en een ingang maken op de startpagina en in het
menu.

## Een vraag doorgeven vanaf de startpagina

Het vraagvak op de startpagina stuurt de bezoeker naar `/vraag` zonder de vraag in de link te zetten. Het zet ze in `sessionStorage` en gaat dan naar de pagina:

```js
sessionStorage.setItem('kk-vraag', JSON.stringify({ v: tekst, t: Date.now() }));
location.href = '/vraag';
```

`assets/vraag.js` leest dat één keer, wist het meteen en stelt de vraag alleen als ze minder dan een minuut oud is. De vraag gaat naar `/api/vraag` met `bron: 'start'`; de Worker bewaart dat in het vragenlog als `h: 'start'` en het dagoverzicht telt die vragen apart. Een link als `/vraag?q=...` bestaat bewust niet.
