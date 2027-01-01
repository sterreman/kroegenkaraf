# Kroeg & Karaf: dagelijkse publicatie

Dit aanvullingspakket gebruikt de websitebestanden aan de root van de bestaande
repository. Upload alle inhoud, inclusief de map `.github`, naar diezelfde root.
Gebruik hiervoor dit pakket, niet het eerdere overdrachtspakket met een map `site`.
De websitebron blijft in `index.html` (de startpagina), `lijst.html`, `kaart.html`, `afspreken.html` en `assets`.

## Proefrun

Open Actions → Kroeg en Karaf dagelijkse publicatie → Run workflow.
Laat de publicatieoptie uitgevinkt. Bekijk na afloop het verslag en download
`kroegenkaraf-proefsite` bij Artifacts. Een commit start geen publicatie.
`ENABLE_DAILY_PUBLICATION` blijft `false` tot de overdracht volledig gecontroleerd is.

Benodigde secrets: `GOOGLE_SERVICE_ACCOUNT_JSON`, `CLOUDFLARE_API_TOKEN`.
Benodigde variabelen: `DRIVE_CSV_FILE_ID`, `CLOUDFLARE_ACCOUNT_ID`,
`ENABLE_DAILY_PUBLICATION`. De fotomap-ID staat in de workflow.
Geheimen horen uitsluitend in GitHub Secrets.

## Bouwproces

Een schone checkout maakt `.publication/site` met alleen de websitebronbestanden.
De Drive-downloads komen in `.publication`, los van de bestaande map `fotos`.
Het bouwscript maakt nieuwe JSON en AVIF-foto's en vult de datum in.
Wrangler publiceert uitsluitend `.publication/site`.
De oorspronkelijke rootbestanden en GitHub-data worden door de workflow niet gewijzigd.

De bestaande CSV-, status-, soort-, coördinaten- en fotocontroles blijven behouden.
Een daling van meer dan 10% in aantal zaken of gekoppelde foto's ten opzichte van
`data/zaken.json` in GitHub blokkeert de publicatie. Dit is een vaste referentie,
geen vergelijking met de vorige succesvolle dag. Werk de referentie bewust bij
als een gecontroleerde inhoudelijke wijziging deze drempel terecht overschrijdt.
De coördinatencontrole gebruikt een benaderende rechthoek, geen gemeentegrenzen.

## Nog vóór activering

De echte Drive-download, volledige bouw, visuele controle en Cloudflare-deploy
moeten in GitHub worden getest. Een betrouwbare vergelijking met de vorige
succesvolle publicatie is nog niet ingericht. Activeer de dagelijkse taak pas
nadat deze punten afgehandeld zijn. Pauzeer Claude vóór de eerste nieuwe publicatie
om twee gelijktijdige publicatiesystemen te vermijden.

De geplande tijd is 02:17 UTC (04:17 Belgische zomertijd, 03:17 wintertijd).
Rapporten staan in Actions, niet in een dagelijks chatbericht.

## Verhalen, gemeentepagina's en foto's met open licentie (10 oktober 2026)

Drie kleine configuratiebestanden in `assets/` sturen de generator (`scripts/cafepaginas.py`):

- `verhalen.json`: welke artikels welke zaken (ID's uit de csv) bespreken. Elke zaak krijgt
  daaruit een blokje Lees ook met een link naar het artikel.
- `gemeenten.json`: elke hoofdgemeente met minstens `drempel` zaken (standaard 3, open en
  gesloten samen) krijgt automatisch een pagina op `/gemeente/<naam>/` en staat op het overzicht
  `/gemeenten`. Namen onder `gemeenten` krijgen altijd een pagina, ook onder de drempel. De pagina
  haalt caf�s, deelgemeenten en gesloten zaken uit de csv.
- `fotos-extern.json`: foto's met een open licentie voor zaken zonder foto op Drive, met
  maker, licentie en bron (die staan onder de foto). Een foto van Drive gaat altijd voor.

Lokaal bouwen en bekijken zonder te publiceren: `python scripts/bouw_lokaal.py <werkmap>`
(standaard met de csv en foto's in `G:\Mijn Drive\Volkscaf�s`), daarna `<werkmap>\site` serveren.
De site draait op Cloudflare met schone urls (`/lijst`, niet `/lijst.html`); canonical en
sitemap gebruiken daarom de schone vorm.

## Op pad in de html (21 oktober 2026)

`assets/oppad.json` is de enige lijst met artikels. Daaruit komen de bronbestanden
die mee naar de bouw gaan, de sitemap, het linkblok in `lijst.html`, de controles en
de kaarten op `/oppad` en de startpagina. Een artikel toevoegen is dus: het
html-bestand aan de root en een regel in `oppad.json` (en in `verhalen.json` als
er cafés in besproken worden). Niets anders.

`scripts/oppad_statisch.py` zet de kaarten na `cafepaginas.py` al in de html, tussen
de markeringen `<!--oppad:...-->`. Zo staan de links naar de artikels er ook voor
wie geen JavaScript uitvoert. De JavaScript tekent alleen nog als die stap
ontbreekt. `scripts/test_oppad.py` controleert dat de markup uit Python
(`scripts/artikels.py`) byte voor byte gelijk is aan die van `assets/oppad.js`;
wie de kaart aanpast, past beide aan.

## Pas open (22 oktober 2026)

`assets/nieuwopen.json` stuurt de tegel Pas open op de startpagina: per zaak de ID, de maand
van (her)opening (`JJJJ-MM`) en `nieuw` of `heropend`. Alleen opnemen als de Info-tekst die
maand vermeldt, en nooit seizoenszaken (zomerbars, winterbars, pop-ups). `cafepaginas.py` zet de zaken die nog geverifieerd zijn in `data/start.json`;
de pagina toont zelf alleen wat de voorbije zes maanden opende, de recentste eerst. Oude
regels mogen blijven staan, ze vallen vanzelf weg.

Sinds 12 november 2026 kan het ook zonder de repo: zet in de Notitie van de zaak een regel
`Pas open: JJJJ-MM nieuw` of `Pas open: JJJJ-MM heropend`. `publiceer.py` leest die bij de
nachtelijke bouw en voegt ze toe aan de kopie van `nieuwopen.json` in de bouwmap; bij
dezelfde ID wint de Notitie. Een poging in een andere vorm (`Pas open: oktober 2026`) geeft een
waarschuwing in het verslag; werknotities als `geen Pas open: seizoenszaak` niet. Zelfde voorwaarden: de Info noemt de maand, geen seizoenszaken,
en een nieuwe uitbater zonder sluiting telt niet als heropening.

## Rooster van Ontdek Belgische cafes (22 oktober 2026)

De zes cafes van de dag komen uit een rooster in `data/start.json` (`rooster`). `cafepaginas.py`
haalt elke nacht het rooster van de live site op en zet het verder: wat al getoond is blijft
staan, nieuwe zaken komen op een willekeurige plek in het nog niet getoonde deel, en elke zaak
komt een keer per ronde. Een nieuwe ronde zet de zaken van het einde van de vorige ronde
achteraan. Het rooster ligt minstens 45 dagen vooruit. Lukt het ophalen niet, dan begint het
rooster opnieuw (geen stop). Lokaal testen: `ROOSTER_BESTAND=<pad naar een start.json>`.
De knop Toon zes andere neemt zaken uit de tweede helft van de huidige ronde, niet die van morgen.
De tegel Laatste ronde werkt op dezelfde manier met een eigen rooster (`ronderooster`, een zaak
per dag, alleen zaken die minstens drie maanden dicht zijn). De knop Een ander verdwenen cafe
loopt verder in de tweede helft van die ronde.
Een zomer- of winterbar buiten haar seizoen (tag Zomerbar of Winterbar) zit niet in de pool van
Ontdek; ze komt er vanzelf weer in als haar seizoen begint. Zet die tags dus niet op een cafe dat
het hele jaar open is en in de zomer ook een zomerbar heeft.

## Eigen formulieren: melden en foto's (6 november 2026)

De site is statisch, maar `/api/*` loopt eerst langs `worker/melding.js`
(`main` en `run_worker_first` in `wrangler.jsonc`). Geen Tally of andere dienst.

- `/api/melding`: het formulier Weet je iets over ... onder elke zaak. Elke melding
  gaat als mail naar de redactie (send_email-binding `MELDER` van Cloudflare Email
  Routing). Niets bewaard.
- `/api/foto`: het fotoformulier. De foto's komen in de Drive-map
  `Foto-inzendingen/Te beoordelen`, met de zaak en de naamsvermelding in de
  eigenschappen van het bestand, en de redactie krijgt een mail met de link.
  **Goedkeuren = de foto naar `Foto-inzendingen/Goedgekeurd` slepen.** Afkeuren =
  verwijderen. `scripts/inzendingen.py` haalt Goedgekeurd elke nacht op; haal je
  er later een foto weg, dan verdwijnt hij ook van de site.

Eenmalig instellen:

1. Cloudflare Email Routing: het ontvangstadres staat als geverifieerd bestemmingsadres.
2. Google Cloud (zelfde project als de service-account): OAuth-client van het type
   Desktop aanmaken en als json downloaden; het toestemmingsscherm op In production.
3. Lokaal: `pip install google-auth-oauthlib` en
   `python scripts/foto_drive_instellen.py client_secret.json`. Dat maakt de mappen
   (recht drive.file: de site ziet alleen wat ze zelf maakte) en drukt de waarden af.
4. De map `Foto-inzendingen` in Drive naar `Volkscafés` slepen (leesrecht voor de bouw).
5. Cloudflare, Worker kroegenkaraf, secrets: `MELDING_AAN`, `GOOGLE_CLIENT_ID`,
   `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `FOTO_TE_BEOORDELEN`.
6. GitHub, Actions-variabele: `DRIVE_FOTO_GOEDGEKEURD_ID`.

Tegen misbruik: per bezoeker 4 en voor iedereen samen 30 inzendingen per minuut
(ratelimit-bindings in `wrangler.jsonc`), hoogstens 30 foto's per dag in Te beoordelen,
en een foto moet aan de eerste bytes herkenbaar een jpg, png of webp zijn.

Zolang iets ontbreekt, weigeren de formulieren netjes en verwijzen ze naar
info@kroegenkaraf.be. De oude Tally-inzendingen (sheet) blijven werken.

## Provinciepagina's en de startpagina in de html (12 november 2026)

`scripts/cafepaginas.py` bouwt per provincie een pagina op `/provincie/<naam>/`. Gemeenten
met een eigen pagina krijgen er een link, de cafés uit kleinere gemeenten staan er zelf.
Samen met de gemeentepagina's heeft zo elke cafépagina een gewone link in de html, ook
voor een zoekmachine die de lijst en de kaart niet uitvoert. De kruimelpaden van café-
en gemeentepagina's en het blok Per provincie op de startpagina verwijzen ernaar; de
url's staan in `sitemap-gemeenten.xml`.

Dezelfde stap zet op de startpagina de zes zaken van Ontdek Belgische cafés en de
provincies al in `index.html`, tussen de markeringen `<!--start:ontdek-->` en
`<!--start:provincies-->`. `assets/start.js` tekent Ontdek daarna opnieuw uit hetzelfde
rooster en laat de provincies staan. Wie de kaart van een Ontdek-zaak aanpast, past
`tekenOntdek()` in `start.js` en `start_statisch()` in `cafepaginas.py` samen aan.

## Titels en structured data (12 november 2026)

Een cafépagina heeft de deelgemeente en de hoofdgemeente in de titel (`Rosa, Ledeberg (Gent)`);
bij een lange naam valt de sitenaam weg. Café-, gemeente- en provinciepagina's krijgen een
`BreadcrumbList` met dezelfde stappen als het zichtbare kruimelpad, en zaken met provincie
Nederland krijgen `addressCountry: NL`.

`scripts/oppad_statisch.py` zet in elk artikel `Article`-data (titel, omschrijving en beeld uit
de head, de datum uit `oppad.json`, de besproken cafés uit `verhalen.json`) en vult
`og:site_name`, `og:locale` en `twitter:card` aan waar ze ontbreken. `/oppad` krijgt een
`CollectionPage`, de startpagina `WebSite` en `Organization`. Alles staat vlak voor `</head>`
tussen markeringen `<!--data:...-->`; in de bronbestanden hoeft daar niets voor te staan.

## Binnenkort open (5 december 2026)

Een zaak die nog moet openen (of na een sluiting heropent) staat op Te checken met een regel
`Opent: JJJJ-MM-DD` (dag bekend) of `Opent: JJJJ-MM` (alleen de maand) in de Notitie.
`publiceer.py` zet alleen die datum als `op` in `zaken.json`; de rest van de Notitie blijft intern.

- Cafépagina, lijst, gemeentepagina en kaart: tot en met de dag of maand van de opening
  "Opent op 8 januari 2027" of "Opent in februari 2027", daarna "Opening aangekondigd"
  (nog niet bevestigd). De status blijft Te checken tot een ronde de zaak op Maps open ziet.
- Startpagina: een eigen blok Binnenkort open, onder Pas open. Openingen staan erin vanaf 90 dagen
  vooraf, de vroegste eerst. Een voorbije, onbevestigde opening blijft er nog 30 dagen achteraan staan. De pagina rekent dat zelf uit, dus het blok veroudert niet zonder bouw.
- Zodra de zaak Geverifieerd is, telt `Opent:` niet meer; dan neemt `Pas open: JJJJ-MM nieuw|heropend`
  het over. Haal de Opent-regel dan wel weg.
- Een Gesloten zaak met nog een Opent-regel geeft een LET OP en wordt genegeerd.
- Zelfde regel op drie plaatsen: `opening()` in `scripts/cafepaginas.py`, `openingInfo()` in
  `assets/gemeen.js` en `binnenkortPool()` in `assets/start.js`.

## De assistent op /vraag (12 december 2026, proefversie)

`/api/vraag` loopt langs `worker/vraag.js` (ingehaakt in `worker/melding.js`). Een eigen
voorselectie uit `data/zaken.json` geeft hoogstens 30 geverifieerde kandidaten; Gemini kiest
daaruit en kan geen zaak verzinnen. Harde daglimiet via het Durable Object `Teller`
(`VRAGEN_PER_DAG`, `VRAGEN_PER_BEZOEKER` in `wrangler.jsonc`). Zonder secret
`GEMINI_API_KEY`, bij een volle limiet of bij een fout toont de pagina de beste treffers
zonder AI. De pagina `vraag.html` staat in `VAST` in `scripts/prepare_build.py`, met
`noindex` en buiten menu en sitemap. Alles over instellen, kosten en aanpassen: `ASSISTENT.md`.
Sinds 12 december 2026 komen de vragen anoniem in een vragenlog (Durable Object `Teller`,
exemplaar `log`, 30 dagen, geen IP of locatie). Een cron om 6.00 UTC mailt het overzicht van
de vorige dag naar `MELDING_AAN` (`scheduled` in `worker/melding.js`).

## Frans en Engels (17 december 2026)

De start, de lijst en de kaart bestaan ook onder `/fr/` en `/en/`. De Nederlandse
pagina's blijven de bron; `scripts/talen.py` maakt de andere versies na
`oppad_statisch.py`, in dezelfde bouw. Wat het doet:

- de vaste tekst in `lijst.html` en `kaart.html` vertalen met `talen/vertalingen.json`;
- `site/assets/taal-fr.js` en `taal-en.js` schrijven: hetzelfde woordenboek voor
  `assets/taal.js`, dat vertaalt wat de browser tekent (filters, lijst, ballonnetjes);
- een korte eigen startpagina per taal maken uit `talen/start.html`;
- hreflang-links en een taalkiezer (NL, FR, EN) zetten, ook op de Nederlandse pagina's;
- de zes pagina's aan `sitemap-paginas.xml` toevoegen.

De data blijft Nederlands. Soort, kenmerken, provincies en plaatsnamen worden pas bij
het tonen vertaald (`T()` en `TP()` in `taal.js`), dus de urls blijven gelijk in elke
taal (`?p=Henegouwen&t=Bruin café`). Zoeken werkt in beide richtingen: op `/fr/` vindt
"Mons" de cafés in Bergen. Info en Kort, de cafepagina's, de gemeentepagina's en de
artikels zijn nog alleen Nederlands.

Een nieuwe zin in `lijst.html`, `kaart.html` of in `T('...')` in een script: zet ze in
`talen/vertalingen.json` onder `fr.tekst` en `en.tekst`. Ontbreekt ze, dan blijft ze
Nederlands en meldt `talen.log` welke zin het is; de publicatie gaat gewoon door.
Een plaatsnaam komt alleen in `plaatsen` als de andere taal echt een eigen naam gebruikt.

## Mijn cafés (proefversie)

`/mijn` bewaart welke cafés je bezocht en waar je nog naartoe wil. Voorlopig alleen voor de
redactie: de aanmeldcode gaat altijd naar `MELDING_AAN`. Er is niets in te stellen; de opslag is
het Durable Object `Lijst` (`worker/mijn.js`), dat Cloudflare bij de eerste deploy aanmaakt.
De knoppen op de cafépagina's (`assets/mijnknoppen.js`) verschijnen alleen als je aangemeld bent.
Openzetten voor bezoekers vraagt een eigen `Lijst` per gebruiker, een mailadres per
aanmelding, een wisknop en een aangepaste privacytekst.
