"""Maakt de Franse en Engelse versies van de gids, na de rest van de bouw.

    site/fr/index.html, site/fr/lijst.html, site/fr/kaart.html   (en hetzelfde onder en/)
    site/assets/taal-fr.js, site/assets/taal-en.js               het woordenboek voor taal.js

De Nederlandse pagina's blijven de bron. Dit script leest site/lijst.html en
site/kaart.html zoals publiceer.py, cafepaginas.py en oppad_statisch.py ze
achterlaten, en vertaalt de vaste tekst erin met talen/vertalingen.json. Wat de
browser zelf tekent (de lijst, de filters, de ballonnetjes) vertaalt assets/taal.js
met hetzelfde woordenboek. De startpagina in een andere taal is een eigen, korte
pagina (talen/start.html), want de Nederlandse startpagina bestaat vooral uit
verhalen en beschrijvingen die nog niet vertaald zijn.

Wat er verder gebeurt:
- elke versie krijgt hreflang-links naar de andere twee, ook de Nederlandse;
- bovenaan staat een taalkiezer (NL, FR, EN);
- links naar de start, de lijst en de kaart blijven in de taal van de pagina;
  andere pagina's (cafés, gemeenten, artikels) bestaan alleen in het Nederlands;
- de sitemap krijgt de zes nieuwe pagina's erbij.

Een vaste tekst zonder vertaling blijft Nederlands en staat in het verslag. Dat
houdt de publicatie niet tegen: een nieuwe zin in lijst.html mag nooit de nacht
blokkeren. Een ontbrekende pagina of een kapotte structuur stopt de bouw wel.
"""
import hashlib
import html
import json
import os
import re
from pathlib import Path

ORIGIN = os.environ.get('SITE_ORIGIN', 'https://kroegenkaraf.be').rstrip('/')
SITE = Path('site')
BRON = Path('talen')
TALEN = ('fr', 'en')
PAGINAS = {'lijst': 'lijst.html', 'kaart': 'kaart.html'}
NAAM = {'nl': 'Nederlands', 'fr': 'Français', 'en': 'English'}
LOCALE = {'nl': 'nl_BE', 'fr': 'fr_BE', 'en': 'en_GB'}
# Tekst die in elke taal dezelfde blijft.
NEUTRAAL = {'Kroeg & Karaf', 'Google Maps', 'OpenStreetMap', 'NL', 'FR', 'EN'}

OVERSLAAN = re.compile(r'(<script\b.*?</script>|<style\b.*?</style>|<title\b.*?</title>|<!--.*?-->)', re.S)
ATTRIBUUT = re.compile(r'\b(alt|title|placeholder|aria-label|data-tekst)="([^"]*)"')


def url(taal, pagina):
    pad = '' if pagina == 'start' else pagina
    return f'{ORIGIN}/{pad}' if taal == 'nl' else f'{ORIGIN}/{taal}/{pad}'


def hreflang(pagina):
    regels = [f'<link rel="alternate" hreflang="{t}" href="{url(t, pagina)}">' for t in ('nl', *TALEN)]
    regels.append(f'<link rel="alternate" hreflang="x-default" href="{url("nl", pagina)}">')
    return '\n'.join(regels)


def taalkiezer(taal, pagina, woorden):
    pad = lambda t: url(t, pagina)[len(ORIGIN):]
    links = ''.join(
        f'<a href="{pad(t)}" hreflang="{t}" lang="{t}" title="{NAAM[t]}"'
        + (' aria-current="true"' if t == taal else '') + f'>{t.upper()}</a>'
        for t in ('nl', *TALEN))
    return f'<nav class="talen" aria-label="{html.escape(woorden.get("Taal", "Taal"))}">{links}</nav>'


class Vertaler:
    def __init__(self, woorden):
        self.woorden = woorden
        self.ontbreekt = set()

    def zoek(self, tekst):
        sleutel = html.unescape(tekst)
        if sleutel in self.woorden:
            return self.woorden[sleutel]
        if sleutel not in NEUTRAAL and re.search(r'[^\W\d_]', sleutel):
            self.ontbreekt.add(sleutel)
        return None

    def tekst(self, s):
        kern = s.strip()
        if not kern:
            return s
        t = self.zoek(kern)
        return s if t is None else s.replace(kern, html.escape(t, quote=False), 1)

    def tag(self, tag):
        if tag.startswith(('<meta', '<link', '<script', '<!')):
            return tag
        def attr(m):
            t = self.zoek(m.group(2)) if m.group(2).strip() else None
            return m.group(0) if t is None else f'{m.group(1)}="{html.escape(t, quote=True)}"'
        return ATTRIBUUT.sub(attr, tag)

    def html(self, t):
        delen = OVERSLAAN.split(t)
        for i in range(0, len(delen), 2):   # de oneven delen zijn script, style, title, commentaar
            delen[i] = ''.join(self.tag(m.group(1)) if m.group(1) else self.tekst(m.group(2))
                               for m in re.finditer(r'(<[^>]+>)|([^<]+)', delen[i]))
        return ''.join(delen)


def absolute_paden(t):
    """Onder /fr/ zou assets/lijst.css naar /fr/assets/ wijzen."""
    return re.sub(r'\b(src|href)="(?!/|#|[a-z]+:)([^"]+)"', r'\1="/\2"', t)


def taal_links(t, taal):
    """Start, lijst en kaart blijven in dezelfde taal; de rest bestaat alleen in het Nederlands."""
    def zet(m):
        pagina = m.group(2) or ''
        return f'{m.group(1)}="/{taal}/{pagina}{m.group(3)}"'
    return re.sub(r'\b(href|data-doel|action)="/(lijst|kaart)?((?:[?#][^"]*)?)"', zet, t)


def zet_kop(t, taal, pagina, tekst, n):
    """Titel, beschrijving en canonical vervangen; hreflang erbij."""
    titel = html.escape(tekst['titel'])
    beschrijving = html.escape(tekst['beschrijving'].format(n=n))
    t, a = re.subn(r'<title>.*?</title>', f'<title>{titel}</title>', t, count=1, flags=re.S)
    t, b = re.subn(r'<meta name="description" content="[^"]*">',
                   f'<meta name="description" content="{beschrijving}">', t, count=1)
    t, c = re.subn(r'<link rel="canonical" href="[^"]*">',
                   f'<link rel="canonical" href="{url(taal, pagina)}">\n' + hreflang(pagina), t, count=1)
    if (a, b, c) != (1, 1, 1):
        raise SystemExit(f'STOP: titel, beschrijving of canonical niet gevonden in {pagina} ({taal}).')
    return t


def kiezer_erin(t, taal, pagina, woorden):
    t, n = re.subn(r'(<nav class="hoofdnav"[^>]*>.*?</nav>)',
                   lambda m: m.group(1) + taalkiezer(taal, pagina, woorden), t, count=1, flags=re.S)
    if n != 1:
        raise SystemExit(f'STOP: het hoofdmenu niet gevonden in {pagina} ({taal}); geen plaats voor de taalkiezer.')
    return t


def woordenboek_js(taal, data):
    inhoud = ('/* Gemaakt door scripts/talen.py uit talen/vertalingen.json. Niet met de hand bewerken. */\n'
              f'window.VERTALING = {json.dumps(data[taal]["tekst"], ensure_ascii=False, sort_keys=True)};\n'
              f'window.PLAATSNAMEN = {json.dumps(data[taal]["plaatsen"], ensure_ascii=False, sort_keys=True)};\n')
    naam = f'taal-{taal}.js'
    (SITE / 'assets' / naam).write_text(inhoud, encoding='utf-8')
    return f'/assets/{naam}?v={hashlib.sha1(inhoud.encode()).hexdigest()[:10]}'


def provincies(data_rijen, taal, tekst):
    tel = {}
    for d in data_rijen:
        if d.get('s') != 'Gesloten' and d.get('p'):
            tel[d['p']] = tel.get(d['p'], 0) + 1
    sorteer = sorted(tel.items(), key=lambda x: -x[1])
    sep = ' ' if taal == 'fr' else ','
    getal = lambda n: f'{n:,}'.replace(',', sep)
    return ''.join(
        f'<li><a href="/{taal}/lijst?p={html.escape(p)}"><span>{html.escape(tekst.get(p, p))}</span>'
        f'<span class="stip" aria-hidden="true"></span><span class="n">{getal(n)}</span></a></li>'
        for p, n in sorteer)


def main():
    data = json.loads((BRON / 'vertalingen.json').read_text(encoding='utf-8'))
    rijen = json.loads((SITE / 'data/zaken.json').read_text(encoding='utf-8'))
    n_open = sum(1 for d in rijen if d.get('s') != 'Gesloten')
    bron = {}
    for pagina, bestand in PAGINAS.items():
        pad = SITE / bestand
        if not pad.exists():
            raise SystemExit(f'STOP: {bestand} ontbreekt; geen vertaalde versie mogelijk.')
        bron[pagina] = pad.read_text(encoding='utf-8')
        if '/assets/taal.js' not in bron[pagina]:
            raise SystemExit(f'STOP: {bestand} laadt assets/taal.js niet; de vertaalde versie zou Nederlands tekenen.')

    # De Nederlandse versies: alleen hreflang en de taalkiezer erbij.
    for pagina, bestand in PAGINAS.items():
        t = re.sub(r'(<link rel="canonical" href="[^"]*">)', lambda m: m.group(1) + '\n' + hreflang(pagina),
                   bron[pagina], count=1)
        (SITE / bestand).write_text(kiezer_erin(t, 'nl', pagina, {}), encoding='utf-8')
    start_nl = SITE / 'index.html'
    if start_nl.exists():
        t = start_nl.read_text(encoding='utf-8')
        t = re.sub(r'(<link rel="canonical" href="[^"]*">)', lambda m: m.group(1) + '\n' + hreflang('start'), t, count=1)
        if 'hreflang="fr"' not in t:   # de startpagina heeft geen canonical: dan voor </head>
            t = t.replace('</head>', hreflang('start') + '\n</head>', 1)
        # de startpagina heeft een eigen kop (kopknoppen); de kiezer staat in de topbalk
        t = t.replace('<span id="toptelling"></span>',
                      '<span id="toptelling"></span>' + taalkiezer('nl', 'start', {}), 1)
        start_nl.write_text(t, encoding='utf-8')

    sjabloon = (BRON / 'start.html').read_text(encoding='utf-8')
    verslag = []
    for taal in TALEN:
        woorden = data[taal]['tekst']
        paginas = data[taal]['paginas']
        map_ = SITE / taal
        map_.mkdir(exist_ok=True)
        script = woordenboek_js(taal, data)
        v = Vertaler(woorden)
        for pagina, bestand in PAGINAS.items():
            t = bron[pagina].replace('<html lang="nl">', f'<html lang="{taal}">', 1)
            t = zet_kop(t, taal, pagina, paginas[pagina], n_open)
            # het blok met links voor wie geen script uitvoert, wijst naar Nederlandse artikels
            t = re.sub(r'<p class="laden">Bekijk de .*?</p>', '', t, flags=re.S)
            t = v.html(t)
            t = absolute_paden(t)
            t = taal_links(t, taal)
            t = kiezer_erin(t, taal, pagina, woorden)
            t = t.replace('<script src="/assets/taal.js', f'<script src="{script}"></script>\n<script src="/assets/taal.js', 1)
            (map_ / bestand).write_text(t, encoding='utf-8')
        s = paginas['start']
        vul = {k: html.escape(str(w)) for k, w in s.items()}
        vul.update(taal=taal, locale=LOCALE[taal], canonical=url(taal, 'start'),
                   beschrijving=html.escape(s['beschrijving'].format(n=n_open)))
        t = re.sub(r'\{\{(\w+)\}\}', lambda m: vul[m.group(1)], sjabloon)
        t = t.replace('<!--hreflang-->', hreflang('start'))
        t = t.replace('<!--talen-->', taalkiezer(taal, 'start', woorden))
        t = t.replace('<!--provincies-->', provincies(rijen, taal, woorden))
        if '{{' in t:
            raise SystemExit(f'STOP: talen/start.html heeft een veld zonder tekst ({taal}).')
        (map_ / 'index.html').write_text(t, encoding='utf-8')
        verslag.append(f'{taal}: start, lijst en kaart klaar; {len(woorden)} zinnen, '
                       f'{len(data[taal]["plaatsen"])} plaatsnamen')
        for zin in sorted(v.ontbreekt):
            verslag.append(f'  LET OP ({taal}): nog geen vertaling voor "{zin}"')

    # De sitemap met vaste pagina's krijgt de vertaalde versies erbij.
    sm = SITE / 'sitemap-paginas.xml'
    if sm.exists():
        extra = ''.join(f'<url><loc>{url(t, p)}</loc></url>\n' for t in TALEN for p in ('start', 'lijst', 'kaart'))
        sm.write_text(sm.read_text(encoding='utf-8').replace('</urlset>', extra + '</urlset>', 1), encoding='utf-8')
    print('\n'.join(verslag))


if __name__ == '__main__':
    main()
