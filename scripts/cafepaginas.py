"""Geeft elke zaak een eigen pagina op /cafe/<plaats>/<naam>/.

Draait in .publication, na publiceer.py en voor check_build.py. Leest
site/data/zaken.json en schrijft:

  site/cafe/<plaats>/<naam>/index.html   de pagina van de zaak
  site/cafe/<plaats>/<naam>/deel.jpg     het kaartje dat WhatsApp en co tonen
  site/data/slugs.json                   het register met de vaste url's
  site/sitemap.xml, site/robots.txt, site/llms.txt, site/feed.xml, site/_redirects

en zet de url van elke zaak als veld 'u' terug in zaken.json, zodat de lijst en
de kaart ernaar kunnen linken.

Vaste url's
-----------
Een gedeelde link mag nooit breken, ook niet als de naam of de gemeente later
verbeterd wordt. Daarom wordt een url niet elke nacht opnieuw uit de naam
afgeleid. Het register data/slugs.json wordt mee gepubliceerd en bij de volgende
bouw van de live site teruggehaald: wie er al in staat, houdt zijn url.

Een zaak wordt in het register teruggevonden
  1. op naam en gemeente, precies zoals ze er stonden;
  2. anders op de kern van de naam (zonder Café, De, 't, ...) samen met dezelfde
     hoofdgemeente of een ligging binnen 300 meter. Zo overleeft een url een
     verbeterde schrijfwijze of een deelgemeente die erbij komt.
Een zaak die uit de lijst verdwijnt, verliest haar pagina maar niet haar link:
_redirects stuurt de oude url door naar de zaak die nu op die plek staat, of
anders naar de lijst gefilterd op de gemeente. Een eenmaal gebruikte url wordt
nooit aan een andere zaak gegeven.

Is de live site onbereikbaar, dan stopt de bouw. Zonder register zouden
hernoemde zaken stilletjes een nieuwe url krijgen en oude links breken. Pas bij
een 404 (het register bestaat nog niet) begint het register van nul.
"""
import datetime
import email.utils
import heapq
import html
import json
import math
import os
import random
import re
import shutil
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

import artikels as A

ORIGIN = os.environ.get('SITE_ORIGIN', 'https://kroegenkaraf.be').rstrip('/')
SITE = Path('site')
REPO = Path(__file__).resolve().parents[1]
FONTS = Path(__file__).resolve().parent / 'fonts'
REGISTER = 'data/slugs.json'

DUN_WOORDEN = 15     # Info korter dan dit: pagina krijgt noindex en staat niet in de sitemap
BUREN = 5            # zoveel zaken in het blok In de buurt
BUREN_MAX_KM = 15    # verder weg telt niet meer als in de buurt

MAANDEN = ('januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli',
           'augustus', 'september', 'oktober', 'november', 'december')

VOOR = ('cafe', 'cafee', 'eetcafe', 'eetkafee', 'kafee', 'taverne', 'herberg',
        'bistro', 'brasserie', 'de', 'den', 'het', 't', 'in', 'bij', 'oud', 'oude')


# ---- kleine hulpjes ----------------------------------------------------------

def zonder_accent(t):
    t = unicodedata.normalize('NFD', t or '')
    return ''.join(c for c in t if unicodedata.category(c) != 'Mn')


def sleutel(t):
    return re.sub(r'[^a-z0-9]+', '', zonder_accent(t).lower())


def url_deel(t):
    """Leesbaar stuk url: 'Café 't Hoekske' wordt 'cafe-t-hoekske'."""
    t = zonder_accent(t).lower().replace("'", '').replace('’', '')
    t = t.replace('&', ' en ')
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-') or 'zaak'


def kern(naam):
    w = [x for x in re.split(r"[^A-Za-z0-9À-ſ]+", naam or '') if x]
    while len(w) > 1 and sleutel(w[0]) in VOOR:
        w.pop(0)
    return sleutel(''.join(w)) or sleutel(naam)


def plaats(g):
    """'Wespelaar (Haacht)' wordt 'Wespelaar'."""
    return (g or '').split(' (')[0].strip()


def hoofdgemeente(g):
    m = re.search(r'\(([^)]+)\)', g or '')
    return (m.group(1) if m else g or '').strip()


def km(a, b):
    r = math.pi / 180
    h = (math.sin((b[0] - a[0]) * r / 2) ** 2
         + math.cos(a[0] * r) * math.cos(b[0] * r) * math.sin((b[1] - a[1]) * r / 2) ** 2)
    return 12742 * math.asin(math.sqrt(min(1, h)))


def afstand_tekst(x):
    if x < 1:
        return f'{max(10, round(x * 100) * 10)} m'
    return (f'{x:.1f}' if x < 10 else f'{x:.0f}').replace('.', ',') + ' km'


def dun(d):
    """Een pagina met (bijna) geen Info is voor een zoekmachine een sjabloon met een
    adres. Zulke pagina's blijven bereikbaar en gedeelde links werken, maar ze vragen
    Google niet om ze op te nemen tot er een echte beschrijving is."""
    return len((d.get('i') or '').split()) < DUN_WOORDEN


def iso_dag(t):
    m = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})', (t or '').strip())
    return m.group(0) if m else ''


def laatst_gewijzigd(d):
    return max(iso_dag(d.get('v')), iso_dag(d.get('z')), iso_dag(d.get('d')))


def sitemap_bestand(items):
    """items: (url, lastmod of '')"""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + ''.join(f'<url><loc>{e(u)}</loc>' + (f'<lastmod>{m}</lastmod>' if m else '') + '</url>\n'
                      for u, m in items)
            + '</urlset>\n')


def datum(t):
    maand = re.fullmatch(r'(\d{4})-(\d{2})', (t or '').strip())
    if maand and 1 <= int(maand.group(2)) <= 12:
        return f'{MAANDEN[int(maand.group(2)) - 1]} {maand.group(1)}'
    m = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})', (t or '').strip())
    if not m:
        return (t or '').strip()
    j, mnd, d = map(int, m.groups())
    return f'{d} {MAANDEN[mnd - 1]} {j}'


def e(t):
    return html.escape(t or '', quote=True)


def alineas(t):
    """Info in alinea's: elke regelovergang in de cel begint een nieuwe alinea."""
    return [a.strip() for a in re.split(r'\r?\n', t or '') if a.strip()]


def kort(t, n=158):
    t = re.sub(r'\s+', ' ', t or '').strip()
    if len(t) <= n:
        return t
    return t[:n].rsplit(' ', 1)[0].rstrip(',;:.') + '…'


def maps_zoek(d):
    q = ', '.join(x for x in (d.get('n'), d.get('a'), d.get('g'), 'België') if x)
    return 'https://www.google.com/maps/search/?api=1&query=' + urllib.parse.quote(q)


def maps_route(d):
    q = ', '.join(x for x in (d.get('n'), d.get('a'), d.get('g'), 'België') if x)
    return 'https://www.google.com/maps/dir/?api=1&destination=' + urllib.parse.quote(q)


# ---- het register ------------------------------------------------------------

def haal_register():
    if os.environ.get('SLUGS_BESTAND'):          # enkel om lokaal te testen
        p = Path(os.environ['SLUGS_BESTAND'])
        return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None
    nonce = datetime.datetime.now(datetime.timezone.utc).timestamp()
    req = urllib.request.Request(f'{ORIGIN}/{REGISTER}?bouw={nonce}',
                                 headers={'Cache-Control': 'no-cache',
                                          'User-Agent': 'KroegEnKaraf-publicatie/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise SystemExit(f'STOP: register met vaste urls niet op te halen ({exc}). '
                         'Zonder register kunnen gedeelde links breken.')
    except (OSError, ValueError) as exc:
        raise SystemExit(f'STOP: register met vaste urls niet op te halen ({exc}). '
                         'Zonder register kunnen gedeelde links breken.')


def ken_urls_toe(data, register):
    oud = list(register.get('zaken', [])) if register else []
    weg_oud = list(register.get('weg', [])) if register else []
    for x in oud + weg_oud:
        if not (isinstance(x, dict) and isinstance(x.get('u'), str)
                and x['u'].startswith('cafe/')):
            raise SystemExit('STOP: het register met vaste urls is ongeldig.')
    bezet = {x['u'] for x in oud} | {x['u'] for x in weg_oud}
    vrij = set(range(len(oud)))
    toegekend = {}

    # 1. zelfde naam en gemeente
    per_sleutel = {}
    for i, x in enumerate(oud):
        per_sleutel.setdefault((sleutel(x.get('n')), sleutel(x.get('g'))), []).append(i)
    for j, d in enumerate(data):
        kand = [i for i in per_sleutel.get((sleutel(d['n']), sleutel(d.get('g'))), []) if i in vrij]
        if kand:
            toegekend[j] = oud[kand[0]]['u']
            vrij.discard(kand[0])

    # 2. zelfde kern van de naam, en dezelfde hoofdgemeente of vlakbij
    hernoemd = 0
    for j, d in enumerate(data):
        if j in toegekend:
            continue
        kand = []
        for i in vrij:
            x = oud[i]
            if kern(x.get('n')) != kern(d['n']):
                continue
            zelfde_gem = sleutel(hoofdgemeente(x.get('g'))) == sleutel(hoofdgemeente(d.get('g')))
            dichtbij = ('lat' in x and 'lat' in d
                        and km((x['lat'], x['lon']), (d['lat'], d['lon'])) < .3)
            if zelfde_gem or dichtbij:
                kand.append(i)
        if len(kand) == 1:
            toegekend[j] = oud[kand[0]]['u']
            vrij.discard(kand[0])
            hernoemd += 1
            print(f'  url behouden na wijziging: {oud[kand[0]].get("n")} '
                  f'({oud[kand[0]].get("g")}) is nu {d["n"]} ({d.get("g")})')

    # 3. nieuwe zaken krijgen een nieuwe url, nooit een die al ooit gebruikt is
    nieuw = 0
    for j, d in enumerate(data):
        if j in toegekend:
            continue
        basis = f'cafe/{url_deel(plaats(d.get("g")) or d.get("p") or "belgie")}/{url_deel(d["n"])}'
        u, n = basis, 2
        while u in bezet:
            u, n = f'{basis}-{n}', n + 1
        bezet.add(u)
        toegekend[j] = u
        nieuw += 1

    for j, d in enumerate(data):
        d['u'] = toegekend[j]

    weg = weg_oud + [oud[i] for i in sorted(vrij)]
    print(f'vaste urls: {len(data) - nieuw - hernoemd} ongewijzigd, {hernoemd} behouden '
          f'na een naamswijziging, {nieuw} nieuw, {len(vrij)} zaken uit de lijst verdwenen')
    return weg


def nieuw_register(data, weg):
    def item(d):
        x = {'u': d['u'], 'n': d['n'], 'g': d.get('g', '')}
        if 'lat' in d:
            x['lat'], x['lon'] = d['lat'], d['lon']
        return x
    return {'schema': 1, 'zaken': [item(d) for d in data], 'weg': weg}


def zelfde_naam(a, b):
    """Is de ene naam een variant van de andere? 'Sfeercafé De Punt' en 'De Punt',
    'Eetkaffee 't Smiske' en ''t Smiske', 'Den Engel' en 'Den Enghel',
    'Brouwershof (De Snoek)' en 'Het Mout- & Brouwhuis De Snoek'."""
    def vormen(n):
        n = n or ''
        stukken = [n, re.sub(r'\([^)]*\)', ' ', n)] + re.findall(r'\(([^)]*)\)', n)
        return {kern(s) for s in stukken if len(kern(s)) >= 4}
    return any(_lijkt(x, y) for x in vormen(a) for y in vormen(b))


def _lijkt(ka, kb):
    if ka in kb or kb in ka:
        return True
    # een letter verschil in een naam van minstens vijf tekens
    if abs(len(ka) - len(kb)) <= 1 and min(len(ka), len(kb)) >= 5:
        kort, lang = sorted((ka, kb), key=len)
        fouten = sum(1 for i in range(len(kort)) if kort[i] != lang[i])
        if len(kort) == len(lang):
            return fouten <= 1
        return any(lang[:i] + lang[i + 1:] == kort for i in range(len(lang)))
    return False


def doorverwijzingen(data, weg):
    """Oude url's van verdwenen zaken: naar de zaak op dezelfde plek, anders naar
    de lijst gefilterd op de gemeente.

    Dezelfde plek is binnen 15 meter, of binnen 150 meter als de naam een
    variant is (twee vermeldingen van een zaak die samengevoegd werden, met
    coordinaten uit verschillende bronnen)."""
    regels = []
    for x in weg:
        doel = None
        if 'lat' in x:
            kand = sorted(((km((x['lat'], x['lon']), (d['lat'], d['lon'])), d)
                           for d in data if 'lat' in d
                           and abs(d['lat'] - x['lat']) < .01 and abs(d['lon'] - x['lon']) < .01),
                          key=lambda t: t[0])
            naamgenoot = [d for a, d in kand if a < .15 and zelfde_naam(x.get('n'), d['n'])]
            if naamgenoot:
                doel = f'/{naamgenoot[0]["u"]}/'
            elif kand and kand[0][0] < .015:   # zelfde adres, niet de buren
                doel = f'/{kand[0][1]["u"]}/'
        if not doel:
            doel = (GEMEENTE_URL.get(sleutel(hoofdgemeente(x.get('g'))))
                    or '/lijst?q=' + urllib.parse.quote(plaats(x.get('g')) or ''))
        regels.append(f'/{x["u"]}/ {doel} 301')
        regels.append(f'/{x["u"]} {doel} 301')
    return regels


# ---- in de buurt -------------------------------------------------------------

def zoek_buren(data):
    # Een zomer- of winterbar buiten haar seizoen is dan dicht en hoort niet in het blok
    # In de buurt. De pagina's worden elke nacht gebouwd, dus dit volgt de maand.
    open_ = [d for d in data if 'lat' in d and d.get('s') != 'Gesloten'
             and seizoenslabel(d) != 'Nu buiten seizoen']
    buren = {}
    for d in data:
        if 'lat' not in d:
            continue
        p = (d['lat'], d['lon'])
        kand = []
        for x in open_:
            if x is d:
                continue
            # snelle voorselectie in graden, pas dan de echte afstand
            if abs(x['lat'] - p[0]) > .15 or abs(x['lon'] - p[1]) > .25:
                continue
            a = km(p, (x['lat'], x['lon']))
            if a <= BUREN_MAX_KM:
                kand.append((a, x['u'], x))
        buren[d['u']] = [(a, x) for a, _, x in heapq.nsmallest(BUREN, kand)]
    return buren


# ---- het deelkaartje ---------------------------------------------------------

MARINE, CREME, VERMILJOEN, GRIJS = (19, 39, 56), (247, 238, 223), (239, 106, 64), (154, 169, 182)
W, H = 1200, 630


def lettertype(naam, grootte, gewicht=None, breedte=100):
    f = ImageFont.truetype(str(FONTS / naam), grootte)
    if gewicht:
        try:
            f.set_variation_by_axes([gewicht, breedte] if naam == 'Archivo.ttf' else [gewicht])
        except (OSError, ValueError):
            pass
    return f


def breek(draw, tekst, font, breedte):
    woorden, regels, huidig = tekst.split(), [], ''
    for w in woorden:
        proef = (huidig + ' ' + w).strip()
        if draw.textlength(proef, font=font) <= breedte or not huidig:
            huidig = proef
        else:
            regels.append(huidig)
            huidig = w
    if huidig:
        regels.append(huidig)
    return regels


def _kleurmatrix():
    """De css-filter saturate(.7) sepia(.32) contrast(1.15) brightness(.92) uit
    cafe.css als een matrix voor Image.convert, met dezelfde formules als de browser."""
    def sat(v):
        return [[.213 + .787 * v, .715 - .715 * v, .072 - .072 * v],
                [.213 - .213 * v, .715 + .285 * v, .072 - .072 * v],
                [.213 - .213 * v, .715 - .715 * v, .072 + .928 * v]]

    def sep(a):
        i = 1 - a
        return [[.393 + .607 * i, .769 - .769 * i, .189 - .189 * i],
                [.349 - .349 * i, .686 + .314 * i, .168 - .168 * i],
                [.272 - .272 * i, .534 - .534 * i, .131 + .869 * i]]

    m = [[sum(sep(.32)[r][k] * sat(.7)[k][c] for k in range(3)) for c in range(3)] for r in range(3)]
    con, bri = 1.15, .92
    uit = []
    for r in range(3):
        uit += [m[r][0] * con * bri, m[r][1] * con * bri, m[r][2] * con * bri,
                (.5 - .5 * con) * bri * 255]
    return tuple(uit)


KROEGLICHT = _kleurmatrix()


def _randmasker(w, h):
    """De donkere rand uit cafe.css (figure.kopfoto::after) als grijswaardenmasker:
    0 in het midden, 0.6 in de hoeken, ellips naar de vorm van het beeld."""
    stops = ((.45, 0), (.65, .12), (.80, .29), (1.0, .6))
    data = []
    for y in range(h):
        ny = (y + .5 - h / 2) / (h / 2)
        for x in range(w):
            nx = (x + .5 - w / 2) / (w / 2)
            r = math.sqrt(nx * nx + ny * ny) / math.sqrt(2)
            a = 0.0
            for (r0, a0), (r1, a1) in zip(stops, stops[1:]):
                if r0 <= r <= r1:
                    a = a0 + (a1 - a0) * (r - r0) / (r1 - r0)
                    break
            else:
                a = .6 if r > 1 else 0.0
            data.append(round(a * 255))
    masker = Image.new('L', (w, h))
    masker.putdata(data)
    return masker


def kroeglicht(beeld, masker):
    """Dezelfde warme toon en marine rand als de foto op de pagina."""
    beeld = beeld.convert('RGB').convert('RGB', KROEGLICHT)
    return Image.composite(Image.new('RGB', beeld.size, MARINE), beeld, masker)


class Kaartjes:
    def __init__(self):
        self.logo = Image.open(REPO / 'assets/logo.png').convert('RGBA')
        self.rand = _randmasker(460, H)

    def maak(self, d, pad):
        img = Image.new('RGB', (W, H), MARINE)
        draw = ImageDraw.Draw(img)
        foto = None
        if d.get('foto'):
            try:
                foto = Image.open(SITE / 'fotos' / (d['foto'] + '.avif'))
                foto.load()
            except Exception as exc:
                print(f'  LET OP: foto van {d["n"]} niet te lezen voor het deelkaartje: {exc}')
                foto = None

        links, tekstbreedte = 72, 660
        if foto:
            vak = ImageOps.fit(foto.convert('RGB'), (460, H), Image.LANCZOS)
            if d.get('s') == 'Gesloten':
                # zwart-wit, zoals de foto op de pagina zelf (cafe.css)
                vak = ImageEnhance.Contrast(ImageOps.grayscale(vak).convert('RGB')).enhance(1.05)
            else:
                vak = kroeglicht(vak, self.rand)
            img.paste(vak, (W - 460, 0))
            tekstbreedte = W - 460 - links - 56
            logo = self.logo.copy()
            logo.thumbnail((230, 175), Image.LANCZOS)
            img.paste(logo, (links - 6, 44), logo)
            boven = 44 + logo.height + 22
        else:
            logo = self.logo.copy()
            logo.thumbnail((400, 303), Image.LANCZOS)
            img.paste(logo, (W - logo.width - 64, (H - logo.height) // 2), logo)
            tekstbreedte = W - logo.width - 64 - links - 48
            boven = 120

        dicht = d.get('s') == 'Gesloten'
        soortlijn = ' · '.join(x for x in ((d.get('t') or 'Café').upper(),) if x)
        f_klein = lettertype('Archivo.ttf', 28, 700, 85)
        draw.text((links, boven), soortlijn, font=f_klein, fill=VERMILJOEN)
        if dicht:
            # het label staat naast de soort, dan duwt het nooit tegen de voet
            f_band = lettertype('Archivo.ttf', 20, 800)
            label = 'GESLOTEN' + (f' {d["z"]}'.upper() if d.get('z') else '')
            x0 = links + draw.textlength(soortlijn, font=f_klein) + 18
            tb = draw.textlength(label, font=f_band)
            draw.rectangle((x0, boven - 3, x0 + tb + 22, boven + 31), outline=GRIJS, width=2)
            draw.text((x0 + 11, boven + 2), label, font=f_band, fill=GRIJS)

        # naam: zo groot als past, hoogstens drie regels
        # dezelfde smalle, zware Archivo als de naam op de pagina
        for grootte in (112, 100, 90, 80, 72, 64, 56, 50):
            f_naam = lettertype('Archivo.ttf', grootte, 800, 66)
            regels = breek(draw, d['n'], f_naam, tekstbreedte)
            past = all(draw.textlength(r, font=f_naam) <= tekstbreedte for r in regels)
            wees = len(regels) > 1 and min(len(r) for r in regels) < 4   # geen 't alleen op een regel
            if len(regels) <= 3 and past and not wees:
                break
        y = boven + 46
        for r in regels[:3]:
            draw.text((links, y), r, font=f_naam, fill=CREME)
            y += int(grootte * .98)

        f_plaats = lettertype('Petrona.ttf', 38, 500)
        plaatslijn = d.get('g') or d.get('p') or ''
        for r in breek(draw, plaatslijn, f_plaats, tekstbreedte)[:2]:
            y += 14
            draw.text((links, y), r, font=f_plaats, fill=CREME)
            y += 40

        f_voet = lettertype('Archivo.ttf', 24, 600)
        draw.text((links, H - 64), 'kroegenkaraf.be', font=f_voet, fill=GRIJS)
        pad.parent.mkdir(parents=True, exist_ok=True)
        img.save(pad, 'JPEG', quality=84, optimize=True, progressive=True)


# ---- de pagina ---------------------------------------------------------------

MERK = {
    'fb': '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z"/></svg>',
    'ig': '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 0C8.74 0 8.333.015 7.053.072 5.775.132 4.905.333 4.14.63c-.789.306-1.459.717-2.126 1.384S.935 3.35.63 4.14C.333 4.905.131 5.775.072 7.053.012 8.333 0 8.74 0 12s.015 3.667.072 4.947c.06 1.277.261 2.148.558 2.913.306.788.717 1.459 1.384 2.126.667.666 1.336 1.079 2.126 1.384.766.296 1.636.499 2.913.558C8.333 23.988 8.74 24 12 24s3.667-.015 4.947-.072c1.277-.06 2.148-.262 2.913-.558.788-.306 1.459-.718 2.126-1.384.666-.667 1.079-1.335 1.384-2.126.296-.765.499-1.636.558-2.913.06-1.28.072-1.687.072-4.947s-.015-3.667-.072-4.947c-.06-1.277-.262-2.149-.558-2.913-.306-.789-.718-1.459-1.384-2.126C21.319 1.347 20.651.935 19.86.63c-.765-.297-1.636-.499-2.913-.558C15.667.012 15.26 0 12 0zm0 2.16c3.203 0 3.585.016 4.85.071 1.17.055 1.805.249 2.227.415.562.217.96.477 1.382.896.419.42.679.819.896 1.381.164.422.36 1.057.413 2.227.057 1.266.07 1.646.07 4.85s-.015 3.585-.074 4.85c-.061 1.17-.256 1.805-.421 2.227-.224.562-.479.96-.899 1.382-.419.419-.824.679-1.38.896-.42.164-1.065.36-2.235.413-1.274.057-1.649.07-4.859.07-3.211 0-3.586-.015-4.859-.074-1.171-.061-1.816-.256-2.236-.421-.569-.224-.96-.479-1.379-.899-.421-.419-.69-.824-.9-1.38-.165-.42-.359-1.065-.42-2.235-.045-1.26-.061-1.649-.061-4.844 0-3.196.016-3.586.061-4.861.061-1.17.255-1.814.42-2.234.21-.57.479-.96.9-1.381.419-.419.81-.689 1.379-.898.42-.166 1.051-.361 2.221-.421 1.275-.045 1.65-.06 4.859-.06l.045.03zm0 3.678a6.162 6.162 0 1 0 0 12.324 6.162 6.162 0 0 0 0-12.324zM12 16c-2.21 0-4-1.79-4-4s1.79-4 4-4 4 1.79 4 4-1.79 4-4 4zm7.846-10.405a1.441 1.441 0 0 1-2.88 0 1.44 1.44 0 0 1 2.88 0z"/></svg>',
}
SPELD = ('<svg viewBox="0 0 24 24" aria-hidden="true">'
         '<path class="pin" d="M12 2.2a7 7 0 0 0-7 7c0 5.25 7 12.6 7 12.6s7-7.35 7-12.6a7 7 0 0 0-7-7z"/>'
         '<circle class="dot" cx="12" cy="9.2" r="2.5"/></svg>')
ICOON_ROUTE = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.5 21.5 12 12 21.5 2.5 12z"/>'
               '<path d="M9 14v-2.5a1.5 1.5 0 0 1 1.5-1.5H15M13 8l2 2-2 2"/></svg>')
ICOON_DEEL = ('<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="18" cy="5" r="2.6"/>'
              '<circle cx="6" cy="12" r="2.6"/><circle cx="18" cy="19" r="2.6"/>'
              '<path d="m8.3 13.3 7.4 4.4M15.7 6.3l-7.4 4.4"/></svg>')

VERSIE = 'cafe-20270102'

ICOON_WEB = ('<svg class="lijn" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.2"/>'
             '<path d="M2.8 12h18.4M12 2.8c2.6 2.6 3.8 5.7 3.8 9.2s-1.2 6.6-3.8 9.2c-2.6-2.6-3.8-5.7-3.8-9.2'
             's1.2-6.6 3.8-9.2z"/></svg>')


def domein(url):
    """'https://www.cafederoos.be/menu' wordt 'cafederoos.be'."""
    h = urllib.parse.urlsplit(url).netloc.lower()
    return h[4:] if h.startswith('www.') else h


ICOON_FOTO = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 8.5h4l1.8-2.5h6.4L17 8.5h4V19H3z"'
              ' fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>'
              '<circle cx="12" cy="13.3" r="3.3" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>')

# Bezoekers sturen hun foto in via het eigen formulier op de pagina (worker/melding.js,
# /api/foto). De foto's komen in de Drive-map Te beoordelen; inzendingen.py haalt
# wat naar Goedgekeurd versleept is op. (Vroeger liep dit via Tally; die
# goedgekeurde inzendingen haalt inzendingen.py nog steeds uit de sheet.)
CONTACT = 'info@kroegenkaraf.be'   # voor correcties, zoals op de privacypagina
# Het meldformulier onder elke zaak post naar het eigen meldpunt (worker/melding.js),
# dat de melding als mail naar de redactie stuurt. Eén knop, één tekstvak: wie iets
# kwijt wil (een fout, een sluiting, een weetje of een anekdote) schrijft het gewoon.
MELD_VRAAG_OPEN = ('Gesloten, verhuisd of klopt er iets anders niet? Of ken je een leuk weetje '
                   'of een anekdote over de zaak? Schrijf het hier.')
MELD_VRAAG_DICHT = ('Weer open, klopt er iets niet, of heb je een herinnering of anekdote over '
                    'de zaak? Schrijf het hier.')
MELD_VRAAG_LIGGING = 'Plak een link van Google Maps of OpenStreetMap, of het juiste adres.'


def fotoformulier(d, naam_gem, oproep_tekst, dicht):
    """Opengeklapt via de knop of via #foto (de tegel Laatste ronde linkt zo)."""
    return (
        '<details class="fotoform" id="foto">'
        f'<summary class="knopje" aria-label="{e(oproep_tekst)}">{ICOON_FOTO}<span>{"Stuur een oude foto" if dicht else "Stuur een foto"}</span></summary>'
        '<form class="kkform" action="/api/foto" method="post" enctype="multipart/form-data">'
        f'<p class="fotohint">{"Een oude foto van de zaak toen ze nog open was" if dicht else "Je eigen foto van de zaak, binnen of buiten"}: '
        'jpg, png of webp, hoogstens drie per keer en 15 MB per foto. We bekijken elke foto voor hij online komt.</p>'
        '<label class="veldlabel" for="ffoto">Foto</label>'
        # android/allowCamera is geen echt type: het zorgt ervoor dat Chrome op Android 14
        # en later in hetzelfde veld ook de camera aanbiedt (met alleen beeldtypes toont het
        # enkel de fotokiezer). Een iPhone biedt Foto nemen sowieso al aan.
        '<input id="ffoto" name="foto" type="file" accept="image/jpeg,image/png,image/webp,android/allowCamera" multiple required>'
        '<label class="veldlabel" for="fnaam">Naam bij de foto <span>leeg is een bezoeker</span></label>'
        '<input id="fnaam" name="naam" type="text" maxlength="80" autocomplete="name">'
        '<label class="veldlabel" for="fmail">Je e-mailadres <span>alleen als je een antwoord wil</span></label>'
        '<input id="fmail" name="mail" type="email" maxlength="200" autocomplete="email">'
        '<label class="akkoord"><input type="checkbox" name="akkoord" value="ja" required>'
        '<span>Ik maakte deze foto zelf, herkenbare mensen erop gaan akkoord, en Kroeg &amp; Karaf '
        'mag hem kosteloos tonen op de site en in een latere app, met mijn naam als ik die invulde.</span></label>'
        '<div class="hp" aria-hidden="true"><label>Laat dit leeg <input name="website" tabindex="-1" autocomplete="off"></label></div>'
        f'<input type="hidden" name="slug" value="{e(d["u"])}">'
        f'<input type="hidden" name="zaak" value="{e(naam_gem)}">'
        '<input type="hidden" name="t" value="">'
        '<button type="submit" class="meldknop">Verstuur</button>'
        '<p class="meldstatus" role="status" aria-live="polite"></p>'
        '<p class="meldnoot">Je blijft eigenaar van je foto. <a href="/privacy#fotos">Privacy</a></p>'
        '</form></details>')


def meldformulier(d, naam_gem, dicht):
    vraag = MELD_VRAAG_DICHT if dicht else MELD_VRAAG_OPEN
    return (
        f'<section class="melden" id="melden" aria-labelledby="meldkop">'
        f'<h2 class="meldkop sr" id="meldkop">Iets verkeerd, een opmerking of een leuk weetje over {e(d["n"])}?</h2>'
        '<form class="meldform kkform" action="/api/melding" method="post">'
        f'<input type="hidden" name="soort" value="melding" data-vraag="{e(vraag)}" data-ligging="{e(MELD_VRAAG_LIGGING)}">'
        f'<button type="button" class="meldopen knopje" aria-expanded="false" aria-controls="meldrest">{ICOON_PEN}<span>Meld een wijziging of sluiting</span></button>'
        '<div class="meldrest" id="meldrest">'
        '<label class="veldlabel" for="mbericht">Wat wil je ons laten weten?</label>'
        f'<textarea id="mbericht" name="bericht" rows="4" maxlength="3000" required placeholder="{e(vraag)}"></textarea>'
        '<label class="veldlabel" for="mmail">Je e-mailadres <span>alleen als je een antwoord wil</span></label>'
        '<input id="mmail" name="mail" type="email" maxlength="200" autocomplete="email">'
        '<div class="hp" aria-hidden="true"><label>Laat dit leeg <input name="website" tabindex="-1" autocomplete="off"></label></div>'
        f'<input type="hidden" name="slug" value="{e(d["u"])}">'
        f'<input type="hidden" name="zaak" value="{e(naam_gem)}">'
        '<input type="hidden" name="t" value="">'
        '<button type="submit" class="meldknop">Verstuur</button>'
        '<p class="meldstatus" role="status" aria-live="polite"></p>'
        '<p class="meldnoot">We krijgen alleen wat je hier invult en gebruiken het om de gids bij te werken. '
        f'<a href="/privacy#melden">Privacy</a> · liever mailen? <a href="mailto:{CONTACT}">{CONTACT}</a></p>'
        '</div></form>'
        + '</section>')


ICOON_PEN = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16z M13.5 6.5l4 4"'
             ' fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>')
MAX_FOTOS = 5        # zoveel foto's toont een pagina hoogstens

KORT_VERHAAL = 480   # tot zoveel tekens blijft de hele beschrijving bovenaan


def status_blok(d):
    """Alleen of de zaak gecontroleerd is (de datum in Geverifieerd op).
    Openingsuren staan, als we ze kennen, in de Info van de zaak."""
    if d.get('s') == 'Gesloten':
        return ''
    o = opening(d)
    if o and o[0] == 'binnenkort':
        return (f'<p class="controle">Nog niet open. De opening staat gepland {e(o[1])}.</p>')
    if o:
        return (f'<p class="controle">De opening stond gepland {e(o[1])}, maar is nog niet '
                'bevestigd. Controleer voor je bezoek of de zaak al open is.</p>')
    if d.get('s') != 'Geverifieerd':
        return ('<p class="controle">Status nog te bevestigen. Controleer voor je bezoek of de '
                'zaak nog open is.</p>')
    # Zeg wat er nagekeken is, niet alleen dat er iets nagekeken is.
    wanneer = f'Open bevonden op {e(datum(d["v"]))}' if d.get('v') else 'Open bevonden bij de laatste controle'
    return (f'<p class="controle bevonden"><strong>{wanneer}</strong>'
            '<span>Nagekeken via Google Maps en andere openbare bronnen.</span></p>')


ZIN = re.compile(r"(?<=[a-zà-ÿ0-9)]{2}[.!?])\s+(?=[A-ZÀ-Ý'‘])")


def lead_en_rest(info):
    """De eerste zin van Info als introductie, als die kort genoeg is. De rest
    blijft gewone tekst. Er wordt niets herschreven, alleen gesplitst."""
    al = alineas(info)
    if not al:
        return '', []
    zinnen = ZIN.split(al[0], maxsplit=1)
    eerste = zinnen[0].strip()
    if len(eerste) > 190:
        return '', al
    rest = ([zinnen[1].strip()] if len(zinnen) > 1 else []) + al[1:]
    return eerste, rest


def naam_html(n):
    """Alleen 't en zijn varianten blijven met een vaste spatie aan het volgende
    woord, zodat 't nooit alleen op een regel staat. Langere voorwoorden niet:
    die zouden met het volgende woord een blok vormen dat niet meer past."""
    return re.sub(r"(?<![^\s(])([’'‘]t)\s+", lambda m: m.group(1) + '\u00a0',
                  e(n).replace('&#x27;', "'"))


_MAAT = None


def langste_blok_em(n):
    """Breedte in em van het langste stuk van de naam dat niet mag breken, gemeten
    in dezelfde smalle Archivo als op de pagina. De css laat de naam krimpen tot
    dat stuk op een regel past, zodat geen woord ooit middendoor gaat."""
    global _MAAT
    if _MAAT is None:
        _MAAT = lettertype('Archivo.ttf', 1000, 800, 66)
    tekst = re.sub(r"(?<![^\s(])([’'‘]t)\s+", lambda m: m.group(1) + '\u00a0', n)
    blokken = [b for b in re.split(r'[ \t\n-]+', tekst) if b]
    breedste = max((_MAAT.getlength(b) for b in blokken), default=0)
    return round(breedste / 1000 * 1.04 + .02, 3)


def plaats_html(g):
    """'Borgerhout (Antwerpen)': de hoofdgemeente iets stiller."""
    m = re.fullmatch(r'(.*?)\s*\(([^)]+)\)', g or '')
    if m:
        return f'{e(m.group(1))} <span>({e(m.group(2))})</span>'
    return e(g)


def feed_tekst(artikels):
    """feed.xml: de verhalen van Op pad als RSS 2.0, het recentste eerst. `artikels`
    komt geordend binnen (A.ordenen); een artikel zonder datum staat er niet in."""
    def rfc822(dag):
        d = datetime.datetime.strptime(dag, '%Y-%m-%d').replace(tzinfo=datetime.timezone.utc)
        return email.utils.format_datetime(d)
    items = [a for a in artikels if iso_dag(a.get('datum'))]
    regels = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        '<channel>',
        '<title>Kroeg &amp; Karaf · Op pad</title>',
        f'<link>{e(ORIGIN)}/oppad</link>',
        '<description>Verhalen en uitstappen langs Belgische cafés.</description>',
        '<language>nl-BE</language>',
        f'<atom:link href="{e(ORIGIN)}/feed.xml" rel="self" type="application/rss+xml"/>',
    ]
    if items:
        regels.append(f'<lastBuildDate>{rfc822(max(iso_dag(a["datum"]) for a in items))}</lastBuildDate>')
    for a in items:
        url = ORIGIN + a['url']
        regels.append(
            '<item>'
            f'<title>{e(a["titel"].rstrip("."))}</title>'
            f'<link>{e(url)}</link>'
            f'<guid isPermaLink="true">{e(url)}</guid>'
            f'<pubDate>{rfc822(iso_dag(a["datum"]))}</pubDate>'
            + (f'<category>{e(a["rubriek"])}</category>' if a.get('rubriek') else '')
            + (f'<description>{e(a["omschrijving"])}</description>' if a.get('omschrijving') else '')
            + '</item>')
    regels += ['</channel>', '</rss>', '']
    return '\n'.join(regels)


def llms_tekst(data, gemeenten, provincies, artikels):
    """llms.txt: een korte wegwijzer voor AI-assistenten (llmstxt.org). Elke nacht
    opnieuw geschreven, zodat de aantallen kloppen met de gids."""
    n_open = sum(d.get('s') != 'Gesloten' for d in data)
    regels = [
        '# Kroeg & Karaf',
        '',
        f'> Onafhankelijke gids voor Belgische cafés en volkscafés: {n_open} zaken in '
        f'{len(gemeenten)} gemeenten. Geen betaalde vermeldingen, geen sponsors; '
        'uitbaters beheren hun pagina niet zelf.',
        '',
        '## Opbouw',
        '',
        '- Elk café heeft een eigen pagina op /cafe/<plaats>/<naam>/ met een beschrijving, '
        'het adres en de status (open of gesloten). De url van een café verandert niet.',
        '- Elke cafépagina bevat schema.org-gegevens (BarOrPub) als JSON-LD.',
        '- Per gemeente en per provincie is er een overzichtspagina.',
        '- De site bestaat ook in het Frans (/fr/) en het Engels (/en/).',
        '',
        '## Ingangen',
        '',
        f'- [Alle cafés]({ORIGIN}/lijst): de volledige lijst, te doorzoeken en te filteren',
        f'- [Kaart]({ORIGIN}/kaart): alle cafés op de kaart',
    ]
    if gemeenten:
        regels.append(f'- [Cafés per gemeente]({ORIGIN}/gemeenten): {len(gemeenten)} gemeentepagina\'s')
    regels += [f'- [{provincie_titel(pv["naam"])}]({ORIGIN}/{pv["u"]}/)' for pv in provincies.values()]
    regels.append(f'- [Sitemap]({ORIGIN}/sitemap.xml)')
    if artikels:
        regels.append(f'- [Feed van de verhalen]({ORIGIN}/feed.xml): RSS')
    if artikels:
        regels += ['', '## Verhalen', '']
        regels += [f'- [{a["titel"].rstrip(".")}]({ORIGIN}{a["url"]})' for a in artikels]
    regels += [
        '',
        '## Gebruik',
        '',
        '- Verwijs bij een aanbeveling naar de pagina van het café.',
        '- Een café kan sluiten of van uren veranderen. De cafépagina is de actuele bron; '
        'raad aan om voor vertrek de zaak zelf te bellen.',
        '',
    ]
    return '\n'.join(regels)


def json_ld(d, url, beeld):
    if d.get('s') == 'Gesloten':
        return ''
    x = {'@context': 'https://schema.org', '@type': 'BarOrPub', 'name': d['n'],
         'url': url, 'image': beeld}
    if d.get('p') == 'Nederland':
        adres = {'@type': 'PostalAddress', 'addressLocality': hoofdgemeente(d.get('g')),
                 'addressCountry': 'NL'}
    else:
        adres = {'@type': 'PostalAddress', 'addressLocality': hoofdgemeente(d.get('g')),
                 'addressRegion': d.get('p', ''), 'addressCountry': 'BE'}
    if d.get('a'):
        adres['streetAddress'] = d['a']
    x['address'] = adres
    if 'lat' in d:
        x['geo'] = {'@type': 'GeoCoordinates', 'latitude': d['lat'], 'longitude': d['lon']}
    if d.get('i'):
        x['description'] = ' '.join(alineas(d['i']))
    zelf = [v for v in (d.get('w'), d.get('fb'), d.get('ig')) if v]
    if zelf:
        x['sameAs'] = zelf
    blob = json.dumps(x, ensure_ascii=False).replace('</', '<\\/')
    return f'<script type="application/ld+json">{blob}</script>\n'


def kruimel_ld(stappen):
    """BreadcrumbList uit [(naam, url), ...]; dezelfde stappen als het zichtbare kruimelpad,
    met de pagina zelf als laatste. Stappen zonder eigen pagina (een zoekopdracht) blijven weg."""
    rij = [(n, u) for n, u in stappen if n and u]
    if len(rij) < 2:
        return ''
    x = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': i + 1, 'name': n,
         'item': u if u.startswith('http') else ORIGIN + u} for i, (n, u) in enumerate(rij)]}
    blob = json.dumps(x, ensure_ascii=False).replace('</', '<\\/')
    return f'<script type="application/ld+json">{blob}</script>\n'


def fotolijst(d):
    if d.get('fotos'):
        return d['fotos'][:MAX_FOTOS]
    return [{'f': d['foto']}] if d.get('foto') else []


_BREED = {}


def breed_foto(naam):
    """Is deze foto liggend en groot genoeg om over de hele breedte van de kop te
    staan? Kleine en staande foto's blijven naast de naam, anders worden ze wazig
    of vreemd bijgesneden. Bij twijfel (bestand niet te openen): nee."""
    if naam not in _BREED:
        try:
            with Image.open(SITE / 'fotos' / f'{naam}.avif') as im:
                b, h = im.size
            _BREED[naam] = b >= 1000 and b / h >= 1.3
        except Exception:
            _BREED[naam] = False
    return _BREED[naam]


def fotoblok(d):
    """Geen foto: niets. Een foto: de foto. Meer: een carrousel om door te vegen."""
    fotos = fotolijst(d)
    if not fotos:
        return ''

    def dia(i, f):
        laden = 'eager' if i == 0 else 'lazy'
        alt = f.get('alt') or (f'Foto van {d["n"]}' + (f', {i + 1} van {len(fotos)}' if len(fotos) > 1 else ''))
        if f.get('lic'):
            # foto met vaste naamsvermelding: maker, licentie en bron als link
            bron = (f'<a href="{e(f["bron"])}" rel="noopener">{e(f["c"])}</a>' if f.get('bron') else e(f['c']))
            lic = (f'<a href="{e(f["licurl"])}" rel="license noopener">{e(f["lic"])}</a>'
                   if f.get('licurl') else e(f['lic']))
            bij = f'<figcaption>Foto: {bron}, {lic}</figcaption>'
        else:
            bij = (f'<figcaption>Foto: {e(f["c"])}</figcaption>' if f.get('c') else '')
        return (f'<img src="/fotos/{e(f["f"])}.avif" alt="{e(alt)}" width="1100" height="733" '
                f'loading="{laden}" decoding="async">{bij}')

    if len(fotos) == 1:
        return f'<figure class="kopfoto">{dia(0, fotos[0])}</figure>'
    dias = ''.join(f'<figure class="dia">{dia(i, f)}</figure>' for i, f in enumerate(fotos))
    return ('<div class="kopfoto carrousel" role="region" aria-roledescription="carrousel" '
            f'aria-label="Foto\'s van {e(d["n"])}">'
            f'<div class="rail" tabindex="0">{dias}</div>'
            '<div class="dianav">'
            '<button type="button" class="vorige" aria-label="Vorige foto">&#8249;</button>'
            f'<span class="teller" aria-live="polite">1 / {len(fotos)}</span>'
            '<button type="button" class="volgende" aria-label="Volgende foto">&#8250;</button>'
            '</div></div>')


def it_code(it):
    return (it.get('code') or '').lower()


def voeg_inzendingen_toe(data):
    """Goedgekeurde bezoekersfoto's (zie inzendingen.py) bij de juiste zaak zetten."""
    pad = Path('inzendingen.json')
    if not pad.exists():
        return
    per_url = {d['u']: d for d in data}
    # Foto's die hun kenmerken verloren (zie inzendingen.py) koppelen we op
    # "Naam, Gemeente", zoals het formulier de zaak doorgeeft. Komt die combinatie
    # meer dan eens voor, dan koppelen we niets.
    per_zaak = {}
    for d in data:
        per_zaak.setdefault(f'{d["n"]}, {d["g"]}' if d.get('g') else d['n'], []).append(d)
    gekoppeld = 0
    items = []
    for it in json.loads(pad.read_text(encoding='utf-8')):
        slug = (it.get('slug') or '').strip('/')
        if slug:
            d = per_url.get(slug)
        else:
            treffers = per_zaak.get(it.get('zaak', ''), [])
            d = treffers[0] if len(treffers) == 1 else None
            slug = it.get('zaak', '')
        items.append((it, slug, d))
    # een foto die de Notitie als "Eerste foto: <code>" aanwijst, komt vooraan;
    # de rest blijft in de volgorde waarin ze binnenkwamen (sort is stabiel)
    items.sort(key=lambda x: not (x[2] and x[2].get('fe') and it_code(x[0]) == x[2]['fe']))
    for it, slug, d in items:
        if d is None:
            print(f'  LET OP: bezoekersfoto voor {slug} hoort bij geen enkele zaak (of bij meer dan een)')
            continue
        fotos = d.setdefault('fotos', [{'f': d['foto']}] if d.get('foto') else [])
        if len(fotos) >= MAX_FOTOS:
            print(f'  LET OP: {d["n"]} heeft al {MAX_FOTOS} foto\'s, bezoekersfoto overgeslagen')
            continue
        naar = d['u'].removeprefix('cafe/').replace('/', '-') + f'-b{len(fotos) + 1}'
        try:
            im = ImageOps.exif_transpose(Image.open(it['bestand']))
            im.load()
        except Exception as exc:
            print(f'  LET OP: bezoekersfoto voor {d["n"]} niet te openen: {exc}')
            continue
        (SITE / 'fotos').mkdir(exist_ok=True)
        groot = im.copy()
        groot.thumbnail((1100, 900), Image.LANCZOS)
        # opnieuw opslaan zonder exif: de locatie en het toestel gaan er zo uit
        groot.convert('RGB').save(SITE / 'fotos' / f'{naar}.avif', 'AVIF', quality=58)
        if not d.get('foto'):
            ImageOps.fit(im, (92, 92), Image.LANCZOS).convert('RGB').save(
                SITE / 'fotos' / f'{naar}-klein.avif', 'AVIF', quality=62)
            d['foto'] = naar
        fotos.append({'f': naar, 'c': it.get('naam') or 'een bezoeker'})
        gekoppeld += 1
    print(f"bezoekersfoto's: {gekoppeld} gekoppeld")


def voeg_externe_fotos_toe(data):
    """Foto's met een open licentie voor zaken zonder eigen foto, uit
    assets/fotos-extern.json (per ID: bestand in assets/, alt, maker, licentie en
    bron). Ze krijgen een naamsvermelding onder de foto. Een zaak die al een foto
    van Drive heeft, houdt die."""
    pad = SITE / 'assets/fotos-extern.json'
    if not pad.exists():
        return
    per_id = {d.get('id'): d for d in data if d.get('id')}
    geplaatst = 0
    for i, it in json.loads(pad.read_text(encoding='utf-8')).get('fotos', {}).items():
        d = per_id.get(i)
        if d is None:
            print(f'  LET OP: fotos-extern.json noemt {i}, maar die zaak staat niet (meer) in de lijst.')
            continue
        if d.get('foto'):
            continue
        naar = d['u'].removeprefix('cafe/').replace('/', '-') + '-e'
        try:
            im = ImageOps.exif_transpose(Image.open(SITE / it['bestand']))
            im.load()
        except Exception as exc:
            print(f'  LET OP: foto voor {d["n"]} niet te openen: {exc}')
            continue
        (SITE / 'fotos').mkdir(exist_ok=True)
        groot = im.copy()
        groot.thumbnail((1100, 900), Image.LANCZOS)
        groot.convert('RGB').save(SITE / 'fotos' / f'{naar}.avif', 'AVIF', quality=58)
        ImageOps.fit(im, (92, 92), Image.LANCZOS).convert('RGB').save(
            SITE / 'fotos' / f'{naar}-klein.avif', 'AVIF', quality=62)
        d['foto'] = naar
        d['fotos'] = [{'f': naar, 'alt': it['alt'], 'c': it['maker'], 'bron': it['bron'],
                       'lic': it['licentie'], 'licurl': it['licentie_url']}]
        geplaatst += 1
    print(f"foto's met open licentie: {geplaatst} geplaatst")


# Zomer- en winterbars blijven het hele jaar Geverifieerd in de csv; het seizoen toont
# de site zelf. De pagina's worden elke nacht opnieuw gebouwd, dus het label volgt de maand.
SEIZOENEN = {
    'Zomerbar': ('Alleen open in de zomer', {5, 6, 7, 8, 9}),      # mei tot en met september
    'Winterbar': ('Alleen open in de winter', {11, 12, 1, 2, 3}),  # november tot en met maart
}


def seizoenslabel(d, vandaag=None):
    """Label voor een open zaak met de tag Zomerbar of Winterbar, anders een lege string.

    Een zaak met beide tags (zoals Zuiderbad) krijgt het label van het lopende seizoen
    en is alleen in april en oktober buiten seizoen."""
    tags = d.get('tags') or []
    if d.get('s') == 'Gesloten' or not any(t in tags for t in SEIZOENEN):
        return ''
    maand = (vandaag or datetime.date.today()).month
    for tag, (label, maanden) in SEIZOENEN.items():
        if tag in tags and maand in maanden:
            return label
    return 'Nu buiten seizoen'


# Een aangekondigde opening ("Opent: JJJJ-MM(-DD)" in de Notitie, als 'op' in de data).
# De zaak blijft Te checken tot een ronde haar op Google Maps open ziet; dan wordt ze
# Geverifieerd met Pas open en telt 'op' niet meer. Tot en met de dag (of de maand) van
# de opening heet ze "binnenkort", daarna "aangekondigd": de site beweert dan niet dat
# ze open is. start.js en gemeen.js rekenen op dezelfde manier.
BINNENKORT_DAGEN = 90     # zo ver vooruit staat een opening op de startpagina
AANGEKONDIGD_DAGEN = 30   # zo lang na de datum blijft een onbevestigde opening daar staan


def opening(d, vandaag=None):
    """(fase, datumtekst, begin, einde) of None. fase is 'binnenkort' of 'aangekondigd'."""
    if d.get('s') != 'Te checken':
        return None
    m = re.fullmatch(r'(\d{4})-(\d{2})(?:-(\d{2}))?', d.get('op') or '')
    if not m:
        return None
    j, mnd, dag = int(m[1]), int(m[2]), m[3] and int(m[3])
    begin = datetime.date(j, mnd, dag or 1)
    einde = begin if dag else (datetime.date(j + mnd // 12, mnd % 12 + 1, 1) - datetime.timedelta(days=1))
    tekst = f'op {dag} {MAANDEN[mnd - 1]} {j}' if dag else f'in {MAANDEN[mnd - 1]} {j}'
    fase = 'binnenkort' if (vandaag or vandaag_be()) <= einde else 'aangekondigd'
    return fase, tekst, begin, einde


def openinglabel(d, vandaag=None):
    o = opening(d, vandaag)
    if not o:
        return ''
    return f'Opent {o[1]}' if o[0] == 'binnenkort' else 'Opening aangekondigd'


def pagina(d, buren):
    url = f'{ORIGIN}/{d["u"]}/'
    beeld = f'{ORIGIN}/{d["u"]}/deel.jpg'
    dicht = d.get('s') == 'Gesloten'
    gem = d.get('g') or ''
    adres = ', '.join(x for x in (d.get('a'), gem) if x)
    # Mensen zoeken op naam plus plaats, de ene keer de deelgemeente (rosa ledeberg),
    # de andere keer de stad (poechenellekelder brussel): allebei in de titel.
    titel = f'{d["n"]}, {gem}' if gem else d['n']
    # Google kapt een titel af rond 60 tekens; bij een lange naam gaat de sitenaam eraf.
    paginatitel = titel if len(titel) + 16 > 65 else f'{titel} | Kroeg & Karaf'
    omschrijving = kort(d.get('k') or d.get('i')) or kort(
        f'{d.get("t") or "Café"} in {gem or d.get("p", "")}'
        + (f', {d["a"]}' if d.get('a') else '') + '. Adres, ligging en cafés in de buurt.')
    if dicht:
        omschrijving = kort(f'Gesloten{" sinds " + d["z"] if d.get("z") else ""}. ' + omschrijving)
    elif openinglabel(d):
        omschrijving = kort(f'{openinglabel(d)}. ' + omschrijving)
    waar = plaats(gem) or d.get("p", "")
    deeltekst = f'{d["n"]} in {waar}, gevonden op Kroeg & Karaf'
    # Wie deelt, kiest eerst wat hij wil zeggen. Bij een gesloten zaak heeft
    # "ik zit hier" of "gaan we eens" geen zin, daar blijft alleen de tip. Een zaak die
    # nog moet openen krijgt geen "ik zit hier".
    nog_dicht = opening(d) is not None
    deelkeuzes = [] if dicht else [
        ('Ik zit hier', f'Ik zit in {d["n"]} in {waar}. Kom af?', 'Kom af?'),
        ('Binnenkort', f'Gaan we binnenkort eens iets drinken in {d["n"]} in {waar}?', 'Iets drinken?'),
        ('Tip', deeltekst, d['n']),
    ]
    if nog_dicht:
        deelkeuzes = [('Binnenkort', f'{d["n"]} in {waar} opent binnenkort. Gaan we eens?', 'Gaan we eens?'),
                      ('Tip', deeltekst, d['n'])]
    q = urllib.parse.quote

    kruimel = ['<a href="/lijst">Alle cafés</a>']
    if d.get('p'):
        kruimel.append(f'<a href="{e(PROVINCIE_URL.get(sleutel(d["p"])) or "/lijst?p=" + q(d["p"]))}">{e(d["p"])}</a>')
    gem_url = GEMEENTE_URL.get(sleutel(hoofdgemeente(gem)))
    if gem and gem_url:
        # de gemeente heeft een eigen pagina; een deelgemeente verwijst naar haar kopje daarop
        kruimel.append(f'<a href="{e(gem_url)}">{e(hoofdgemeente(gem))}</a>')
        if sleutel(plaats(gem)) != sleutel(hoofdgemeente(gem)):
            kruimel.append(f'<a href="{e(gem_url)}#{e(url_deel(plaats(gem)))}">{e(plaats(gem))}</a>')
    elif gem and sleutel(plaats(gem)) != sleutel(d.get('p')):
        kruimel.append(f'<a href="/lijst?q={q(plaats(gem))}">{e(plaats(gem))}</a>')

    kruimel_data = kruimel_ld([('Alle cafés', '/lijst'),
                               (d.get('p'), PROVINCIE_URL.get(sleutel(d.get('p')))),
                               (hoofdgemeente(gem), gem_url if gem else None),
                               (d['n'], url)])

    # ---- de kop: naam, soort, plaats en de eerste zin
    lengte = len(d['n'])
    maat = ' zeerlang' if lengte > 38 else ' lang' if lengte > 20 else ''
    dichtlabel = ''
    if dicht:
        dichtlabel = ('<p class="dichtlabel">Gesloten'
                      + (f' sinds {e(datum(d["z"]))}' if d.get('z') else '') + '</p>')
    seizoen = seizoenslabel(d)
    if seizoen:
        dichtlabel = f'<p class="dichtlabel seizoenlabel">{e(seizoen)}</p>'
    if openinglabel(d):
        dichtlabel = f'<p class="dichtlabel openlabel">{e(openinglabel(d))}</p>'
    soort = f'<p class="soort">{e(d["t"])}</p>' if d.get('t') else ''
    plaatsregel = f'<p class="plaats">{plaats_html(gem)}</p>' if gem else (
        f'<p class="plaats">{e(d["p"])}</p>' if d.get('p') else '')
    # Een korte beschrijving blijft in een stuk bovenaan, naast het praktische blok.
    # Alleen een lange tekst loopt verder onder de kop, met de eerste zin als opening.
    # Staat er een eigen introductie in de kolom Kort, dan opent die de pagina en
    # volgt de hele beschrijving eronder. Anders wordt de eerste zin de opening.
    if d.get('k'):
        lead, rest = d['k'], alineas(d.get('i'))
    else:
        lead, rest = lead_en_rest(d.get('i'))
    kort_verhaal = len(' '.join(alineas(d.get('i')))) <= KORT_VERHAAL
    verhaal = ''
    if kort_verhaal:
        verhaal = ((f'<p class="lead">{e(lead)}</p>' if lead else '')
                   + ''.join(f'<p>{e(a)}</p>' for a in rest))
        rest = []
    elif lead:
        verhaal = f'<p class="lead">{e(lead)}</p>'
    foto = fotoblok(d)
    breed = bool(foto) and breed_foto(fotolijst(d)[0]['f'])
    # Zonder foto vraagt de kop er meteen om, bij een open zaak; het formulier
    # staat onderaan en gaat open via #foto (cafe.js).
    vraagfoto = ('' if foto or dicht else
                 f'<a class="vraagfoto" href="#foto">{ICOON_FOTO}<span>Nog geen foto van {e(d["n"])}. '
                 'Heb jij er een?</span></a>')

    # ---- praktisch: adres, route, delen, links, controle
    acties = []
    if not dicht:
        # Openingsuren tonen we zelf niet (ze veranderen te vaak), maar de weg ernaartoe
        # staat meteen onder de route, zodat niemand ze hoeft te zoeken.
        acties.append(f'<a class="route" href="{e(maps_route(d))}" target="_blank" rel="noopener">'
                      f'{ICOON_ROUTE}<span>Route</span></a>')
        acties.append(f'<a class="uren" href="{e(maps_zoek(d))}" target="_blank" rel="noopener">'
                      f'{SPELD}<span class="lang">Uren op Google Maps</span><span class="kort">Uren op Maps</span></a>')
    deelknop = (f'<button class="link deelknop" id="deel" type="button" aria-expanded="false" '
                f'aria-controls="deelpaneel" data-tekst="{e(deeltekst)}">{ICOON_DEEL}Delen</button>')
    if not dicht:
        acties.append(deelknop)
    links = [] if not dicht else [f'<li>{deelknop}</li>']
    if dicht:
        links.append(f'<li><a class="link" href="{e(maps_zoek(d))}" target="_blank" rel="noopener">'
                     f'{SPELD}Google Maps</a></li>')
    # Website en sociale media van het café zelf: links onder het verhaal, zodat het
    # praktische blok rechts kort blijft. Zonder verhaal staan ze in dat blok.
    socials = []
    if d.get('w') and not dicht:
        socials.append(f'<li><a class="link" href="{e(d["w"])}" target="_blank" rel="noopener">'
                       f'{ICOON_WEB}{e(domein(d["w"]))}</a></li>')
    for sl, naam in (('ig', 'Instagram'), ('fb', 'Facebook')):
        if d.get(sl):
            # alleen het logo: dat kent iedereen; de naam staat erbij voor schermlezers
            socials.append(f'<li><a class="link merklink" href="{e(d[sl])}" target="_blank" rel="noopener" '
                           f'aria-label="{naam}" title="{naam}">{MERK[sl]}</a></li>')
    keuzerij = ''
    if deelkeuzes:
        keuzerij = ('<span class="etiket" id="deelvraag">Wat wil je sturen?</span>'
                    '<div class="segment" role="group" aria-labelledby="deelvraag">'
                    + ''.join(f'<button type="button" class="keuze" aria-pressed="{"true" if i == len(deelkeuzes) - 1 else "false"}" '
                              f'data-tekst="{e(tekst)}" data-onderwerp="{e(onderwerp)}">{e(label)}</button>'
                              for i, (label, tekst, onderwerp) in enumerate(deelkeuzes))
                    + '</div><span class="etiket">Versturen via</span>')
    deelpaneel = (
        f'<div class="deelpaneel" id="deelpaneel" hidden>{keuzerij}<div class="kanalen">'
        f'<a id="deelwa" href="https://wa.me/?text={q(deeltekst + " " + url)}" target="_blank" rel="noopener">WhatsApp</a>'
        f'<a href="https://www.facebook.com/sharer/sharer.php?u={q(url)}" target="_blank" rel="noopener">Facebook</a>'
        f'<a id="deelmail" href="mailto:?subject={q(d["n"])}&amp;body={q(deeltekst + chr(10) + url)}">E-mail</a>'
        '<button type="button" id="kopieer">Kopieer</button></div>'
        '<span class="gekopieerd" id="gekopieerd" role="status"></span>'
        '</div>')
    # De fiche, zoals een kolom op een bierkaart: etiket, stippellijn, waarde.
    def rij(etiket, waarde, klasse=''):
        return (f'<p class="fiche{" " + klasse if klasse else ""}"><span class="etiket">{etiket}</span>'
                f'<span class="stip" aria-hidden="true"></span><span class="waarde">{waarde}</span></p>')
    adresblok = (rij('Adres', e(adres), 'adres') if d.get('a')
                 else rij('Adres', '<span class="onbekend">Nog aan te vullen</span>', 'adres'))
    if d.get('tags'):
        adresblok += ('<p class="fiche kenmerken"><span class="etiket">Kenmerken</span>'
                      f'<span class="waarde">{", ".join(e(t) for t in d["tags"])}</span></p>')
    eetcafe = ('<p class="controle">Een eetcafé: je bent er ook welkom om alleen iets te drinken. '
               '<a href="/over#selectie">Wat komt er in de gids?</a></p>'
               if d.get('t') == 'Eetcafé' and not dicht else '')
    archief = ('<p class="controle">Deze zaak is dicht en blijft als archief in de gids staan.</p>'
               if dicht else '')
    # de controle staat meteen bij het adres; wanneer de zaak in de gids kwam,
    # staat onderaan de pagina
    # Bij een gesloten zaak vragen we een oude foto, zoals de tegel Laatste ronde
    # op de startpagina; een nieuwe foto van een dicht café heeft weinig zin.
    oproep_tekst = (f'Ken je {e(d["n"])}? Stuur je eigen oude foto' if dicht
                    else f'Upload jouw eigen foto van {e(d["n"])}')
    # Melden en foto's insturen gaan via eigen formulieren (worker/melding.js).
    naam_gem = f'{d["n"]}, {gem}' if gem else d['n']
    oproep = fotoformulier(d, naam_gem, oproep_tekst, dicht) + meldformulier(d, naam_gem, dicht)
    # De fotooproep en de correctie staan niet meer in het praktische blok maar onder
    # het verhaal: zo blijft het blok naast de opening kort en schuift het verhaal
    # (op de gsm staat het praktische blok erboven) niet ver naar onderen.
    socialblok = (f'<div class="socials"><ul class="links">{"".join(socials)}</ul></div>' if socials else '')
    if verhaal:
        verhaal += socialblok
    else:
        links += socials
    praktisch = (f'<div class="praktisch">{adresblok}{status_blok(d)}{eetcafe}{archief}'
                 + (f'<div class="acties">{"".join(acties)}</div>' if acties else '')
                 + (f'<ul class="links">{"".join(links)}</ul>' if links else '')
                 + f'{deelpaneel}</div>')
    hulpkop = 'Ken je dit café? Help de gids.' if dicht else 'Ben je hier geweest? Help de gids.'
    jouwcafe = '' if dicht else '<p class="jouwcafe"><a href="/voor-cafes">Is dit jouw café?</a></p>'
    bijdrage = (f'<aside class="bijdrage" aria-labelledby="hulpkop"><h2 id="hulpkop" class="hulpkop">{hulpkop}</h2>'
                f'{oproep}{jouwcafe}</aside>')
    sinds = ''

    # ---- de romp: links de rest van een lange tekst en de ligging, rechts de buurt
    tekst = ''.join(f'<p>{e(a)}</p>' for a in rest)

    buurt = ''
    if buren:
        items = ''.join(
            f'<li><a href="/{x["u"]}/"><span class="bregel"><span class="bnm">{e(x["n"])}</span>'
            f'<span class="stip" aria-hidden="true"></span>'
            f'<span class="bafst">{afstand_tekst(a)}</span></span>'
            f'<span class="bsub">{e(" · ".join(v for v in (x.get("t"), plaats(x.get("g"))) if v))}</span></a></li>'
            for a, x in buren)
        kop = 'Wat er nog open is in de buurt' if dicht else 'In de buurt'
        buurt = (f'<aside class="buurt" aria-labelledby="buurtkop"><h2 id="buurtkop">{kop}</h2>'
                 f'<ol>{items}</ol></aside>')

    # ---- ligging
    if 'lat' in d:
        ligging = {'lat': d['lat'], 'lon': d['lon'], 'n': d['n'], 'dicht': dicht,
                   'buren': [{'lat': x['lat'], 'lon': x['lon'], 'n': x['n'], 'u': x['u']} for _, x in buren]}
        kaart = ('<section class="ligging" aria-labelledby="liggingkop"><h2 id="liggingkop">Ligging</h2>'
                 '<div id="minikaart" role="region" aria-label="Kaart met de ligging"></div>'
                 '<p class="kaartlinks">'
                 + ('' if dicht else f'<a href="/kaart#{d["u"]}">Bekijk op de grote kaart</a>')
                 + f'<a href="{e(maps_zoek(d))}" target="_blank" rel="noopener">Open in Google Maps</a></p>'
                 '<script type="application/json" id="ligging">'
                 + json.dumps(ligging, ensure_ascii=False).replace('</', '<\\/') + '</script></section>')
        leaflet = '<link rel="stylesheet" href="/assets/vendor/leaflet.css">\n'
        leaflet_js = '<script src="/assets/vendor/leaflet.js"></script>\n'
    else:
        kaart = ('<section class="ligging" aria-labelledby="liggingkop"><h2 id="liggingkop">Ligging</h2>'
                 '<p class="geenkaart">De exacte ligging is nog niet vastgelegd. '
                 f'<a href="{e(maps_zoek(d))}" target="_blank" rel="noopener">Zoek op Google Maps</a> of '
                 '<a href="#melden" data-meld="ligging">stuur ons de juiste plek</a>.</p></section>')
        leaflet = leaflet_js = ''

    # De rest van het verhaal krijgt een kop die zegt waarvoor het er staat.
    tekstkop = 'Het verhaal' if dicht else 'Waarom binnenstappen'
    tekstblok = (f'<div class="tekst"><h2 class="tekstkop">{tekstkop}</h2>{tekst}</div>' if tekst else '')
    romp = (f'<div class="romp wrap{" zonderbuurt" if not buurt else ""}">'
            f'<div class="hoofdkolom">{tekstblok}{verhaalblok(d)}{kaart}{bijdrage}{sinds}</div>'
            f'{buurt}</div>')

    klassen = ' '.join(k for k in ('zaak', 'dicht' if dicht else '', 'metfoto' if foto else '',
                                   'breedfoto' if breed else '',
                                   'metverhaal' if verhaal else '') if k)

    robots = '\n<meta name="robots" content="noindex,follow">' if dun(d) else ''
    return f'''<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#132738">
<title>{e(paginatitel)}</title>
<meta name="description" content="{e(omschrijving)}">
<link rel="canonical" href="{e(url)}">{robots}
<meta property="og:type" content="place">
<meta property="og:site_name" content="Kroeg &amp; Karaf">
<meta property="og:locale" content="nl_BE">
<meta property="og:title" content="{e(titel)}">
<meta property="og:description" content="{e(omschrijving)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:image" content="{e(beeld)}">
<meta property="og:image:width" content="{W}">
<meta property="og:image:height" content="{H}">
<meta property="og:image:alt" content="{e(d["n"])}, {e(gem)}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32.png">
<link rel="icon" type="image/png" sizes="16x16" href="/assets/favicon-16.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/assets/site.webmanifest">
<script src="/assets/sw-registreer.js" defer></script>
<meta name="apple-mobile-web-app-title" content="Kroeg &amp; Karaf">
<link rel="stylesheet" href="/assets/fonts/fonts.css">
{leaflet}<link rel="stylesheet" href="/assets/cafe.css?v={VERSIE}">
{json_ld(d, url, beeld)}{kruimel_data}</head>
<body class="cafepagina">
<a class="naarinhoud" href="#inhoud">Naar de inhoud</a>
<header class="balk">
 <div class="wrap">
  <a class="merk" href="/"><img src="/assets/logo-klein.png" alt="Kroeg &amp; Karaf, naar de startpagina" width="275" height="208"></a>
  <p class="merkzin">Voor schoon volk en dorstige zielen</p>
  <nav class="hoofdnav" aria-label="Kroeg &amp; Karaf"><a href="/oppad">Op pad</a><a href="/lijst">Alle cafés</a><a href="/kaart">Kaart</a><a href="/gemeenten">Gemeenten</a><a href="/afspreken">Afspreken</a></nav>
 </div>
</header>

<main id="inhoud">
 <article class="{klassen}" data-id="{e(d.get("id", ""))}" data-naam="{e(d["n"])}" data-gemeente="{e(gem)}" data-url="{e(d["u"])}">
  <div class="kop">
   <div class="wrap">
    <nav class="kruimel" aria-label="Kruimelpad">{' <span aria-hidden="true">/</span> '.join(kruimel)}</nav>
    <div class="kopraster">
     <div class="kopnaam">
      {dichtlabel}{soort}
      <h1 class="naam{maat}" style="--blok:{langste_blok_em(d['n'])}">{naam_html(d["n"])}</h1>
      {plaatsregel}
      {vraagfoto}
     </div>
     {foto}
    </div>
    <div class="kopvoet">
     {f'<div class="verhaal">{verhaal}</div>' if verhaal else ''}
     {praktisch}
    </div>
   </div>
  </div>
  {romp}
 </article>
</main>

<footer class="voet">
 <div class="wrap">
  <nav aria-label="Onderaan"><a href="/">Start</a><a href="/oppad">Op pad</a><a href="/lijst">Alle cafés</a><a href="/kaart">Kaart</a><a href="/afspreken">Afspreken</a><a href="/gemeenten">Gemeenten</a><a href="/voor-cafes">Voor cafés</a><a href="/over">Over</a><a href="/privacy">Privacy</a></nav>
  <p>Kroeg &amp; Karaf, de gids voor schoon volk en dorstige zielen</p>
 </div>
</footer>
{leaflet_js}<script src="/assets/cafe.js?v={VERSIE}"></script>
<script src="/assets/mijnknoppen.js?v={VERSIE}"></script>
</body>
</html>
'''


# ---- gemeentepagina's ------------------------------------------------------------

GEMEENTE_URL = {}     # sleutel(hoofdgemeente) -> '/gemeente/aalst/', gevuld in main()
PROVINCIE_URL = {}    # sleutel(provincie) -> '/provincie/antwerpen/', gevuld in main()
VERHALEN = {}         # ID -> lijst met {url, titel, anker, label}, gevuld in main()


def laad_verhalen():
    """assets/verhalen.json: welke artikels welke zaken bespreken. Daaruit komt
    de teruglink op de cafepagina en het blokje op de gemeentepagina."""
    pad = SITE / 'assets/verhalen.json'
    uit = {}
    if not pad.exists():
        return uit
    for v in json.loads(pad.read_text(encoding='utf-8')).get('verhalen', []):
        for i, c in v.get('cafes', {}).items():
            uit.setdefault(i, []).append({'url': v['url'], 'titel': v['titel'],
                                          'anker': c.get('anker', ''), 'label': c.get('label', ''),
                                          'beeld': c.get('beeld')})
    return uit


def bron_html(b):
    """De bronvermelding van een artikelbeeld, met de links (maker, licentie) zoals in het artikel."""
    tekst = e(b.get('bron', ''))
    for l in b.get('links', []):
        stuk = e(l['tekst'])
        if stuk and stuk in tekst:
            tekst = tekst.replace(stuk, f'<a href="{e(l["url"])}" rel="noopener">{stuk}</a>', 1)
    return tekst


def verhaalbeeld(v, href):
    """Klein beeld uit het artikel naast de link in Lees ook. Het hoort bij het artikel en
    wordt nooit de foto van de zaak: niet in de lijst, de kaart, deel.jpg of json-ld."""
    b = v.get('beeld')
    if not b:
        return ''
    webp = b['bestand']
    avif = webp[:-len('.webp')] + '.avif'
    return (f'<a class="vbeeld" href="{e(href)}" tabindex="-1" aria-hidden="true"><picture>'
            f'<source type="image/avif" srcset="{e(avif)}">'
            f'<img src="{e(webp)}" alt="" width="96" height="96" loading="lazy" decoding="async">'
            '</picture></a>')


def verhaalblok(d):
    items = VERHALEN.get(d.get('id'), [])
    if not items:
        return ''
    regels = ''
    for v in items:
        href = v['url'] + ('#' + v['anker'] if v['anker'] else '')
        beeld = verhaalbeeld(v, href)
        tekst = (f'<a href="{e(href)}">{e(v["titel"])}</a>'
                 + (f'<span class="vlabel">{e(v["label"])}</span>' if v['label'] else ''))
        if beeld:
            bron = v['beeld'].get('bron')
            tekst += f'<span class="vbron">{bron_html(v["beeld"])}</span>' if bron else ''
            regels += f'<p class="metbeeld">{beeld}<span class="vtekst">{tekst}</span></p>'
        else:
            regels += f'<p>{tekst}</p>'
    return ('<aside class="verhaalblok" aria-labelledby="verhaalkop"><h2 id="verhaalkop">Lees ook</h2>'
            f'{regels}</aside>')


def laad_gemeenten(data):
    """assets/gemeenten.json: welke gemeenten een eigen pagina op /gemeente/<naam>/ krijgen.

    Elke hoofdgemeente met minstens 'drempel' zaken (open en gesloten samen) krijgt er
    automatisch een. Daaronder is een pagina niet meer dan een zoekopdracht en blijft de
    gemeente op de lijst gefilterd. Namen onder 'gemeenten' krijgen altijd een pagina,
    ook onder de drempel. De pagina haalt alles uit de csv."""
    pad = SITE / 'assets/gemeenten.json'
    cfg = json.loads(pad.read_text(encoding='utf-8')) if pad.exists() else {}
    drempel = int(cfg.get('drempel', 3))
    altijd = {sleutel(n): n for n in cfg.get('gemeenten', [])}

    per = {}
    for d in data:
        if d.get('g'):
            per.setdefault(sleutel(hoofdgemeente(d['g'])), []).append(d)
    for k, n in altijd.items():
        if k not in per:
            print(f'  LET OP: gemeenten.json noemt {n}, maar geen enkele zaak hoort erbij.')

    def meest(waarden):
        tel = {}
        for w in waarden:
            if w:
                tel[w] = tel.get(w, 0) + 1
        return max(sorted(tel), key=lambda w: tel[w]) if tel else ''

    uit, urls = {}, {}
    for k, leden in per.items():
        if len(leden) < drempel and k not in altijd:
            continue
        naam = altijd.get(k) or meest(hoofdgemeente(d['g']) for d in leden)
        u = f'gemeente/{url_deel(naam)}'
        if u in urls:
            print(f'  LET OP: {naam} en {urls[u]} krijgen dezelfde url {u}; {naam} overgeslagen.')
            continue
        urls[u] = naam
        uit[k] = {'naam': naam, 'u': u, 'leden': leden, 'p': meest(d.get('p') for d in leden)}
    return dict(sorted(uit.items(), key=lambda kv: (sleutel(kv[1]['p']), kv[0])))


def lijst_regel(d, met_plaats=''):
    """met_plaats: de deelgemeente, voor lijsten waar het kopje de hoofdgemeente is."""
    tekst = d.get('k') or lead_en_rest(d.get('i'))[0]
    adres = ', '.join(x for x in (d.get('a'), met_plaats) if x)
    meta = ' · '.join(x for x in (d.get('t'), adres) if x)
    todo = '<span class="gstatus">Status nog te bevestigen</span>' if d.get('s') == 'Te checken' else ''
    if openinglabel(d):
        todo = f'<span class="gstatus">{e(openinglabel(d))}</span>'
    dicht = (f'<span class="gstatus">Gesloten{" sinds " + e(datum(d["z"])) if d.get("z") else ""}</span>'
             if d.get('s') == 'Gesloten' else '')
    return (f'<li><a class="gnaam" href="/{e(d["u"])}/">{e(d["n"])}</a>'
            f'<span class="gmeta">{e(meta)}</span>{todo}{dicht}'
            + (f'<p>{e(tekst)}</p>' if tekst else '') + '</li>')


def gemeente_pagina(g):
    naam, leden = g['naam'], g['leden']
    url = f'{ORIGIN}/{g["u"]}/'
    beeld = f'{url}deel.jpg'
    prov = g.get('p') or leden[0].get('p', '')
    actueel = sorted((d for d in leden if d.get('s') != 'Gesloten'), key=lambda d: sleutel(d['n']))
    dicht = sorted((d for d in leden if d.get('s') == 'Gesloten'), key=lambda d: sleutel(d['n']))
    n_gecontroleerd = sum(d.get('s') == 'Geverifieerd' for d in actueel)
    plaatsen = sorted({plaats(d['g']) for d in leden}, key=sleutel)
    deel = [p for p in plaatsen if sleutel(p) != sleutel(naam)]
    q = urllib.parse.quote

    if not actueel:
        intro = f'In {naam} staan geen open cafés in de gids; de gesloten zaken vind je onderaan.'
    else:
        intro = (f'In {naam} ({prov}) staan {len(actueel)} {"café" if len(actueel) == 1 else "cafés"} in de gids'
                 + (f', waarvan {n_gecontroleerd} online gecontroleerd' if n_gecontroleerd != len(actueel) else
                    ', allemaal online gecontroleerd') + '.')
        deel_open = [p for p in plaatsen if sleutel(p) != sleutel(naam)
                     and any(plaats(d['g']) == p for d in actueel)]
        if deel_open:
            intro += (' De deelgemeente' + ('n ' if len(deel_open) > 1 else ' ')
                      + ', '.join(deel_open[:-1]) + (' en ' if len(deel_open) > 1 else '') + deel_open[-1]
                      + (' horen' if len(deel_open) > 1 else ' hoort') + ' erbij en '
                      + ('staan' if len(deel_open) > 1 else 'staat') + ' onder een eigen kopje.')
    verhalen = []
    for d in leden:
        for v in VERHALEN.get(d.get('id'), []):
            if v['url'] not in [x['url'] for x in verhalen]:
                verhalen.append(v)
    verhaal_html = ''.join(
        f'<p class="gverhaal">Een café uit {e(naam)} komt voor in ons verhaal '
        f'<a href="{e(v["url"])}">{e(v["titel"])}</a>{"" if v["titel"].endswith((".", "!", "?")) else "."}</p>'
        for v in verhalen)

    def groep(lijst, voorvoegsel=''):
        per = {}
        for d in lijst:
            per.setdefault(plaats(d['g']), []).append(d)
        if len(per) == 1 and sleutel(next(iter(per))) == sleutel(naam):
            return '<ul class="glijst">' + ''.join(lijst_regel(d) for d in lijst) + '</ul>'
        uit = ''
        for p in sorted(per, key=lambda p: (sleutel(p) != sleutel(naam), sleutel(p))):
            uit += (f'<h3 id="{voorvoegsel}{e(url_deel(p))}">{e(p)}</h3><ul class="glijst">'
                    + ''.join(lijst_regel(d) for d in per[p]) + '</ul>')
        return uit

    actueel_html = (f'<section aria-labelledby="actueel"><h2 id="actueel">Cafés in {e(naam)}</h2>{groep(actueel)}</section>'
                    if actueel else '')
    dicht_html = (f'<section aria-labelledby="gesloten"><h2 id="gesloten">Gesloten cafés</h2>'
                  '<p>Deze zaken zijn dicht en blijven als archief in de gids staan.</p>'
                  f'{groep(dicht, "gesloten-")}</section>' if dicht else '')
    kaartlinks = (f'<p class="gknoppen"><a class="gknop" href="/kaart?q={q(naam)}">Bekijk {e(naam)} op de kaart</a>'
                  f'<a class="gknop stil" href="/lijst?q={q(naam)}">Zoek in de lijst</a></p>') if actueel else ''
    # Niet de eerste drie in alfabetische volgorde (dan opent elke gemeente met haar
    # brasserieën), maar de zaken met het meeste verhaal, cafés voor eetcafés.
    def voorbeeld(d):
        return (d.get('t') == 'Eetcafé', d.get('s') != 'Geverifieerd',
                -len((d.get('i') or '').split()), sleutel(d['n']))
    namen = [d['n'] for d in sorted(actueel, key=voorbeeld)[:3]]
    # Mensen zoeken ook op "cafe <deelgemeente>" (cafe belsele, cafe langdorp): de
    # deelgemeenten met een open café staan daarom mee in de omschrijving.
    deel_open = [p for p in deel if any(plaats(d['g']) == p for d in actueel)]
    omschrijving = kort(f'{len(actueel)} {"café" if len(actueel) == 1 else "cafés"} in {naam}'
                        + (f' en {", ".join(deel_open[:-1])}{" en " if len(deel_open) > 1 else ""}{deel_open[-1]}'
                           if deel_open else '')
                        + (f', onder meer {", ".join(namen[:-1])}{" en " if len(namen) > 1 else ""}{namen[-1]}.' if namen else '.')
                        + ' Met adres, soort en ligging op de kaart.', 158)
    titel = f'Cafés in {naam}'
    # In de zoekresultaten ook "volkscafés en kroegen", zoals mensen zoeken; de sitenaam
    # valt weg als Google de titel anders zou afkappen (rond 60 tekens).
    paginatitel = f'{titel}: volkscafés en kroegen'
    paginatitel = paginatitel if len(paginatitel) + 16 > 65 else f'{paginatitel} | Kroeg & Karaf'
    ld = {'@context': 'https://schema.org', '@type': 'CollectionPage', 'name': titel, 'url': url,
          'mainEntity': {'@type': 'ItemList', 'itemListElement': [
              {'@type': 'ListItem', 'position': i + 1, 'url': f'{ORIGIN}/{d["u"]}/', 'name': d['n']}
              for i, d in enumerate(actueel)]}}
    blob = json.dumps(ld, ensure_ascii=False).replace('</', '<\\/')
    kruimel_data = kruimel_ld([('Alle cafés', '/lijst'), (prov, PROVINCIE_URL.get(sleutel(prov))),
                               (titel, url)])
    return f'''<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#132738">
<title>{e(paginatitel)}</title>
<meta name="description" content="{e(omschrijving)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Kroeg &amp; Karaf">
<meta property="og:locale" content="nl_BE">
<meta property="og:title" content="{e(titel)}">
<meta property="og:description" content="{e(omschrijving)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:image" content="{e(beeld)}">
<meta property="og:image:width" content="{W}">
<meta property="og:image:height" content="{H}">
<meta property="og:image:alt" content="{e(titel)}, Kroeg &amp; Karaf">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32.png">
<link rel="icon" type="image/png" sizes="16x16" href="/assets/favicon-16.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/assets/site.webmanifest">
<script src="/assets/sw-registreer.js" defer></script>
<meta name="apple-mobile-web-app-title" content="Kroeg &amp; Karaf">
<link rel="stylesheet" href="/assets/fonts/fonts.css">
<link rel="stylesheet" href="/assets/cafe.css?v={VERSIE}">
<link rel="stylesheet" href="/assets/gemeente.css?v={VERSIE}">
<script type="application/ld+json">{blob}</script>
{kruimel_data}</head>
<body class="cafepagina tekstpagina gemeentepagina">
<a class="naarinhoud" href="#inhoud">Naar de inhoud</a>
<header class="balk">
 <div class="wrap">
  <a class="merk" href="/"><img src="/assets/logo-klein.png" alt="Kroeg &amp; Karaf, naar de startpagina" width="275" height="208"></a>
  <p class="merkzin">Voor schoon volk en dorstige zielen</p>
  <nav class="hoofdnav" aria-label="Kroeg &amp; Karaf"><a href="/oppad">Op pad</a><a href="/lijst">Alle cafés</a><a href="/kaart">Kaart</a><a href="/gemeenten">Gemeenten</a><a href="/afspreken">Afspreken</a></nav>
 </div>
</header>

<main id="inhoud">
 <div class="kop">
  <div class="wrap">
   <nav class="kruimel" aria-label="Kruimelpad"><a href="/lijst">Alle cafés</a> <span aria-hidden="true">/</span> <a href="{e(PROVINCIE_URL.get(sleutel(prov)) or '/gemeenten#' + url_deel(prov))}">{e(prov)}</a></nav>
   <h1>{e(titel)}</h1>
   <p class="ondertitel">{e(prov)}</p>
  </div>
 </div>
 <div class="wrap leeskolom">
  <p class="aanhef">{e(intro)}</p>
  {verhaal_html}
  {kaartlinks}
  {actueel_html}
  {dicht_html}
  <p class="tiplink"><a href="/lijst?q={q(naam)}&amp;gemeente={q(naam)}#tip">Mis je een café in {e(naam)}? Geef het door.</a></p>
 </div>
</main>

<footer class="voet">
 <div class="wrap">
  <nav aria-label="Onderaan"><a href="/">Start</a><a href="/oppad">Op pad</a><a href="/lijst">Alle cafés</a><a href="/kaart">Kaart</a><a href="/afspreken">Afspreken</a><a href="/gemeenten">Gemeenten</a><a href="/voor-cafes">Voor cafés</a><a href="/over">Over</a><a href="/privacy">Privacy</a></nav>
  <p>Kroeg &amp; Karaf, de gids voor schoon volk en dorstige zielen</p>
 </div>
</footer>
</body>
</html>
'''


def gemeenten_overzicht(gemeenten):
    """/gemeenten: alle gemeentepagina's per provincie, met het aantal cafés. Dit is de
    toegang voor wie bladert en de plek waar elke gemeentepagina een gewone link krijgt."""
    url = f'{ORIGIN}/gemeenten'
    beeld = f'{ORIGIN}/gemeente/deel.jpg'
    per = {}
    for g in gemeenten.values():
        per.setdefault(g['p'] or 'Andere', []).append(g)
    blokken, inhoud = '', []
    for prov in sorted(per, key=sleutel):
        items = ''
        for g in sorted(per[prov], key=lambda g: sleutel(g['naam'])):
            n_open = sum(d.get('s') != 'Gesloten' for d in g['leden'])
            n_dicht = len(g['leden']) - n_open
            tel = f'{n_open} {"café" if n_open == 1 else "cafés"}' + (f', {n_dicht} gesloten' if n_dicht else '')
            items += f'<li><a class="gnaam" href="/{e(g["u"])}/">{e(g["naam"])}</a><span class="gmeta">{e(tel)}</span></li>'
        anker = url_deel(prov)
        inhoud.append(f'<a href="#{e(anker)}">{e(prov)}</a>')
        pu = PROVINCIE_URL.get(sleutel(prov))
        alle = (f'<p><a href="{e(pu)}">Alle cafés in {e(provincie_zin(prov))}</a>, ook uit de kleinere gemeenten.</p>'
                if pu else '')
        blokken += (f'<section aria-labelledby="{e(anker)}"><h2 id="{e(anker)}">{e(prov)}</h2>'
                    f'<ul class="glijst govz">{items}</ul>{alle}</section>')
    titel = 'Cafés per gemeente'
    omschrijving = kort(f'{len(gemeenten)} Belgische gemeenten met hun cafés, volkscafés en verdwenen kroegen, '
                        'per provincie. Met adres, soort en ligging op de kaart.', 158)
    return f'''<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#132738">
<title>{e(titel)} | Kroeg &amp; Karaf</title>
<meta name="description" content="{e(omschrijving)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Kroeg &amp; Karaf">
<meta property="og:locale" content="nl_BE">
<meta property="og:title" content="{e(titel)}">
<meta property="og:description" content="{e(omschrijving)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:image" content="{e(beeld)}">
<meta property="og:image:width" content="{W}">
<meta property="og:image:height" content="{H}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32.png">
<link rel="icon" type="image/png" sizes="16x16" href="/assets/favicon-16.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/assets/site.webmanifest">
<script src="/assets/sw-registreer.js" defer></script>
<meta name="apple-mobile-web-app-title" content="Kroeg &amp; Karaf">
<link rel="stylesheet" href="/assets/fonts/fonts.css">
<link rel="stylesheet" href="/assets/cafe.css?v={VERSIE}">
<link rel="stylesheet" href="/assets/gemeente.css?v={VERSIE}">
</head>
<body class="cafepagina tekstpagina gemeentepagina">
<a class="naarinhoud" href="#inhoud">Naar de inhoud</a>
<header class="balk">
 <div class="wrap">
  <a class="merk" href="/"><img src="/assets/logo-klein.png" alt="Kroeg &amp; Karaf, naar de startpagina" width="275" height="208"></a>
  <p class="merkzin">Voor schoon volk en dorstige zielen</p>
  <nav class="hoofdnav" aria-label="Kroeg &amp; Karaf"><a href="/oppad">Op pad</a><a href="/lijst">Alle cafés</a><a href="/kaart">Kaart</a><a href="/gemeenten" aria-current="page">Gemeenten</a><a href="/afspreken">Afspreken</a></nav>
 </div>
</header>

<main id="inhoud">
 <div class="kop">
  <div class="wrap">
   <nav class="kruimel" aria-label="Kruimelpad"><a href="/lijst">Alle cafés</a></nav>
   <h1>{e(titel)}</h1>
   <p class="ondertitel">{len(gemeenten)} gemeenten</p>
  </div>
 </div>
 <div class="wrap leeskolom">
  <p class="aanhef">Elke gemeente met minstens drie zaken in de gids heeft een eigen pagina, met de deelgemeenten onder een eigen kopje en de gesloten cafés als archief onderaan. De cafés uit kleinere gemeenten staan op de pagina van hun provincie.</p>
  <nav class="gprov" aria-label="Provincies">{' '.join(inhoud)}</nav>
  {blokken}
 </div>
</main>

<footer class="voet">
 <div class="wrap">
  <nav aria-label="Onderaan"><a href="/">Start</a><a href="/oppad">Op pad</a><a href="/lijst">Alle cafés</a><a href="/kaart">Kaart</a><a href="/afspreken">Afspreken</a><a href="/gemeenten">Gemeenten</a><a href="/voor-cafes">Voor cafés</a><a href="/over">Over</a><a href="/privacy">Privacy</a></nav>
  <p>Kroeg &amp; Karaf, de gids voor schoon volk en dorstige zielen</p>
 </div>
</footer>
</body>
</html>
'''


# ---- provinciepagina's ---------------------------------------------------------
# /provincie/<naam>/: elke gemeente van de provincie. Gemeenten met een eigen pagina
# krijgen een link; de cafés uit kleinere gemeenten staan er zelf, met hun link. Zo
# heeft elke cafépagina minstens één gewone link in de html (gemeente of provincie)
# en hangt ze niet alleen aan de sitemap en aan lijsten die de browser tekent.

def provincie_zin(p):
    return {'Brussel': 'het Brussels Gewest',
            'Nederland': 'Nederland, net over de grens'}.get(p, f'de provincie {p}')


def provincie_titel(p):
    return {'Brussel': 'Cafés in het Brussels Gewest',
            'Nederland': 'Cafés net over de grens in Nederland'}.get(p, f'Cafés in de provincie {p}')


def laad_provincies(data):
    per = {}
    for d in data:
        if d.get('p'):
            per.setdefault(d['p'], []).append(d)
    uit, urls = {}, {}
    for p in sorted(per, key=sleutel):
        u = f'provincie/{url_deel(p)}'
        if u in urls:
            print(f'  LET OP: {p} en {urls[u]} krijgen dezelfde url {u}; {p} overgeslagen.')
            continue
        urls[u] = p
        uit[p] = {'naam': p, 'u': u, 'leden': per[p]}
    return uit


def provincie_pagina(pv, provincies):
    naam, leden = pv['naam'], pv['leden']
    url = f'{ORIGIN}/{pv["u"]}/'
    beeld = f'{url}deel.jpg'
    titel = provincie_titel(naam)
    n_open = sum(d.get('s') != 'Gesloten' for d in leden)
    n_dicht = len(leden) - n_open

    per = {}
    for d in leden:
        per.setdefault(sleutel(hoofdgemeente(d.get('g'))), []).append(d)
    groot, klein = [], []
    for k, rij in per.items():
        gnaam = hoofdgemeente(rij[0].get('g')) or 'Zonder gemeente'
        (groot if k in GEMEENTE_URL else klein).append((gnaam, k, rij))
    groot.sort(key=lambda x: sleutel(x[0]))
    klein.sort(key=lambda x: sleutel(x[0]))

    def tel(rij):
        o = sum(d.get('s') != 'Gesloten' for d in rij)
        return f'{o} {"café" if o == 1 else "cafés"}' + (f', {len(rij) - o} gesloten' if len(rij) - o else '')

    groot_html = ''
    if groot:
        items = ''.join(f'<li><a class="gnaam" href="{e(GEMEENTE_URL[k])}">{e(g)}</a>'
                        f'<span class="gmeta">{e(tel(rij))}</span></li>' for g, k, rij in groot)
        groot_html = (f'<section aria-labelledby="gemeenten"><h2 id="gemeenten">Gemeenten</h2>'
                      f'<ul class="glijst govz">{items}</ul></section>')
    klein_html = ''
    if klein:
        blokken = ''
        for g, k, rij in klein:
            rij = sorted(rij, key=lambda d: (d.get('s') == 'Gesloten', sleutel(d['n'])))
            blokken += (f'<h3 id="{e(url_deel(g))}">{e(g)}</h3><ul class="glijst">'
                        + ''.join(lijst_regel(d, plaats(d.get('g')) if sleutel(plaats(d.get('g'))) != k else '')
                                  for d in rij) + '</ul>')
        klein_html = (f'<section aria-labelledby="kleiner"><h2 id="kleiner">'
                      f'{"Kleinere gemeenten" if groot else "Cafés per gemeente"}</h2>{blokken}</section>')
    andere = ''.join(f'<li><a class="gnaam" href="/{e(o["u"])}/">{e(o["naam"])}</a></li>'
                     for o in provincies.values() if o['naam'] != naam)
    andere_html = (f'<section aria-labelledby="andere"><h2 id="andere">Andere provincies</h2>'
                   f'<ul class="glijst govz">{andere}</ul></section>') if andere else ''

    intro = (f'In {provincie_zin(naam)} {"staat" if n_open == 1 else "staan"} {n_open} '
             f'{"café" if n_open == 1 else "cafés"} in de gids, verspreid over {len(per)} '
             f'{"gemeente" if len(per) == 1 else "gemeenten"}.')
    if n_dicht:
        intro += (f' Daarnaast {"blijft" if n_dicht == 1 else "blijven"} {n_dicht} gesloten '
                  f'{"zaak" if n_dicht == 1 else "zaken"} als archief bewaard.')
    if groot and klein:
        intro += (' Gemeenten met minstens drie zaken hebben een eigen pagina; de cafés uit '
                  'kleinere gemeenten staan eronder.')
    omschrijving = kort(f'{n_open} {"café" if n_open == 1 else "cafés"} in {provincie_zin(naam)}, '
                        f'per gemeente: volkscafés, bruine kroegen en biercafés, met adres en soort.', 158)
    q = urllib.parse.quote
    ld = {'@context': 'https://schema.org', '@type': 'CollectionPage', 'name': titel, 'url': url}
    blob = json.dumps(ld, ensure_ascii=False).replace('</', '<\\/')
    kruimel_data = kruimel_ld([('Alle cafés', '/lijst'), ('Gemeenten', '/gemeenten'), (titel, url)])
    return f'''<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#132738">
<title>{e(titel)} | Kroeg &amp; Karaf</title>
<meta name="description" content="{e(omschrijving)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Kroeg &amp; Karaf">
<meta property="og:locale" content="nl_BE">
<meta property="og:title" content="{e(titel)}">
<meta property="og:description" content="{e(omschrijving)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:image" content="{e(beeld)}">
<meta property="og:image:width" content="{W}">
<meta property="og:image:height" content="{H}">
<meta property="og:image:alt" content="{e(titel)}, Kroeg &amp; Karaf">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32.png">
<link rel="icon" type="image/png" sizes="16x16" href="/assets/favicon-16.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/assets/site.webmanifest">
<script src="/assets/sw-registreer.js" defer></script>
<meta name="apple-mobile-web-app-title" content="Kroeg &amp; Karaf">
<link rel="stylesheet" href="/assets/fonts/fonts.css">
<link rel="stylesheet" href="/assets/cafe.css?v={VERSIE}">
<link rel="stylesheet" href="/assets/gemeente.css?v={VERSIE}">
<script type="application/ld+json">{blob}</script>
{kruimel_data}</head>
<body class="cafepagina tekstpagina gemeentepagina">
<a class="naarinhoud" href="#inhoud">Naar de inhoud</a>
<header class="balk">
 <div class="wrap">
  <a class="merk" href="/"><img src="/assets/logo-klein.png" alt="Kroeg &amp; Karaf, naar de startpagina" width="275" height="208"></a>
  <p class="merkzin">Voor schoon volk en dorstige zielen</p>
  <nav class="hoofdnav" aria-label="Kroeg &amp; Karaf"><a href="/oppad">Op pad</a><a href="/lijst">Alle cafés</a><a href="/kaart">Kaart</a><a href="/gemeenten">Gemeenten</a><a href="/afspreken">Afspreken</a></nav>
 </div>
</header>

<main id="inhoud">
 <div class="kop">
  <div class="wrap">
   <nav class="kruimel" aria-label="Kruimelpad"><a href="/lijst">Alle cafés</a> <span aria-hidden="true">/</span> <a href="/gemeenten">Gemeenten</a></nav>
   <h1>{e(titel)}</h1>
   <p class="ondertitel">{n_open} {"café" if n_open == 1 else "cafés"}</p>
  </div>
 </div>
 <div class="wrap leeskolom">
  <p class="aanhef">{e(intro)}</p>
  <p class="gknoppen"><a class="gknop" href="/kaart?p={q(naam)}">Bekijk {e(naam)} op de kaart</a><a class="gknop stil" href="/lijst?p={q(naam)}">Zoek in de lijst</a></p>
  {groot_html}
  {klein_html}
  {andere_html}
 </div>
</main>

<footer class="voet">
 <div class="wrap">
  <nav aria-label="Onderaan"><a href="/">Start</a><a href="/oppad">Op pad</a><a href="/lijst">Alle cafés</a><a href="/kaart">Kaart</a><a href="/afspreken">Afspreken</a><a href="/gemeenten">Gemeenten</a><a href="/voor-cafes">Voor cafés</a><a href="/over">Over</a><a href="/privacy">Privacy</a></nav>
  <p>Kroeg &amp; Karaf, de gids voor schoon volk en dorstige zielen</p>
 </div>
</footer>
</body>
</html>
'''


# ---- de startpagina in de html ---------------------------------------------------
# Ontdek Belgische cafés en Per provincie werden alleen door start.js getekend. De
# bouw zet nu de zes zaken van vandaag en de provincies al in index.html, tussen de
# markeringen <!--start:...-->. start.js tekent Ontdek daarna gewoon opnieuw (zelfde
# rooster, dus zelfde zes) en laat de provincies staan als ze er al zijn.

def eerste_zin(info):
    # zoals eersteZin() in assets/start.js
    t = (info or '').split('\n')[0].strip()
    m = re.match(r"^(.+?[a-zà-ÿ0-9)]{2}[.!?])\s+[A-ZÀ-Ý'‘]", t)
    zin = (m.group(1) if m else t).strip()
    if len(zin) > 160:
        zin = re.sub(r'[,;:.]$', '', re.sub(r'\s+\S*$', '', zin[:160])) + '…'
    return zin


def kies_rooster(rooster, per_id, vandaag, per=None):
    # zoals kiesRooster() in assets/start.js, zonder de knop Toon zes andere
    per = per or ONTDEK_PER_DAG
    rij = [i for r in rooster.get('rondes', []) for i in r]
    n = len(rij)
    if not n:
        return []
    p = max(0, (vandaag - datetime.date.fromisoformat(rooster['start'])).days * per
            - int(rooster.get('offset', 0)))
    keuze = []
    for k in range(n):
        if len(keuze) >= min(n, per):
            break
        d = per_id.get(rij[(p + k) % n])
        if d and d not in keuze:
            keuze.append(d)
    return keuze


def start_statisch(start, provincies):
    pad = SITE / 'index.html'
    if not pad.exists():
        return
    t = pad.read_text(encoding='utf-8')

    def vul(naam, inhoud):
        nonlocal t
        patroon = re.compile(rf'<!--start:{naam}-->.*?<!--/start:{naam}-->', re.S)
        t, n = patroon.subn(lambda m: f'<!--start:{naam}-->{inhoud}<!--/start:{naam}-->', t)
        if n != 1:
            sys.exit(f'STOP: de markering start:{naam} staat {n} keer in index.html, verwacht: 1.')

    pool = {z['id']: z for z in start.get('zaken', [])
            if z.get('id') and z.get('s') == 'Geverifieerd' and z.get('u') and z.get('i')}
    keuze = kies_rooster(start.get('rooster') or {}, pool, vandaag_be())
    def kort_af(t, n):
        # zoals kortAf in start.js: inkorten op een woordgrens, niet midden in een woord
        t = (t or '').strip()
        if len(t) <= n:
            return t
        return re.sub(r'[,;:.]+$', '', re.sub(r'\s+\S*$', '', t[:n])) + '…'
    # de kaart van vandaag als bierkaart, zelfde opbouw als bierkaartRegel in start.js
    kaarten = ''.join(
        f'<li class="bk{" metfoto" if d.get("foto") else ""}"><a href="/{e(d["u"])}/">'
        + f'<span class="bknr">{i + 1:02d}</span>'
        + f'<span class="bklijf"><span class="bkregel"><span class="bknaam">{e(d["n"])}</span>'
        + '<span class="bkstip" aria-hidden="true"></span>'
        + f'<span class="bkplaats">{e(d.get("g") or d.get("p"))}</span></span>'
        + '<span class="bktekst">' + (f'<span class="bksoort">{e(d["t"])}</span> ' if d.get('t') else '')
        + f'{e(kort_af(d.get("k") or eerste_zin(d.get("i")), 140))}</span></span>'
        + (f'<img class="bkfoto" src="fotos/{e(d["foto"])}-klein.avif" alt="" width="88" height="88" '
           'loading="lazy" decoding="async">' if d.get('foto') else '')
        + '</a></li>'
        for i, d in enumerate(keuze))
    bezig = '' if keuze else ' aria-busy="true"'
    vul('ontdek', f'<ol class="bierkaart" id="ontdeklijst"{bezig}>{kaarten}</ol>')

    def nl(n):
        return f'{n:,}'.replace(',', '.')
    rijen = ''.join(
        f'<li><a href="/{e(provincies[p]["u"])}/"><span>{e(p)}</span><span class="stip" aria-hidden="true"></span>'
        f'<span class="n">{nl(n)}</span></a></li>'
        for p, n in start.get('provincies', []) if p in provincies)
    vul('provincies',
        f'<section class="provincies" id="provincies" aria-labelledby="provkop"{"" if rijen else " hidden"}>\n'
        '  <h2 id="provkop">Per provincie</h2>\n'
        f'  <ul class="provlijst" id="provlijst">{rijen}</ul>\n'
        '  <p class="provvoet"><a href="/gemeenten">Alle gemeenten per provincie</a></p>\n'
        ' </section>')
    pad.write_text(t, encoding='utf-8')
    print(f'startpagina in de html: {len(keuze)} zaken in Ontdek, {rijen.count("<li>")} provincies')


# ---- de startpagina ------------------------------------------------------------

ONTDEK_WOORDEN = 100


def ontdek_pool(data):
    """De pool van Ontdek deze cafés: de vaste ID's uit assets/ontdek.json plus
    elke online gecontroleerde zaak met een beschrijving van minstens
    ONTDEK_WOORDEN woorden. Zo groeit de pool vanzelf mee met elke Info die
    wordt uitgeschreven. Gesorteerd op ID, zodat elke bezoeker dezelfde
    volgorde ziet. Een zomer- of winterbar buiten haar seizoen is dicht en doet niet
    mee; ze keert vanzelf terug zodra haar seizoen begint."""
    vast = json.loads((SITE / 'assets/ontdek.json').read_text(encoding='utf-8')).get('ids', [])
    per_id = {d.get('id'): d for d in data if d.get('id')}
    ids = {i for i in vast if i in per_id}
    ids |= {d['id'] for d in data if d.get('id') and d.get('s') == 'Geverifieerd'
            and len((d.get('i') or '').split()) >= ONTDEK_WOORDEN}
    return sorted(i for i in ids if seizoenslabel(per_id[i]) != 'Nu buiten seizoen')


# ---- het rooster van Ontdek deze cafés --------------------------------------
# Elke dag zes zaken, en elke zaak één keer per ronde. Vroeger rekende de pagina
# de volgorde zelf uit de pool; omdat die pool bijna elke nacht groeit, schoof dan
# alles op en kwamen sommige zaken na een paar dagen al terug terwijl andere lang
# wegbleven. Nu houdt de bouw een rooster bij en geeft het door aan de volgende
# nacht via de gepubliceerde start.json, zoals het register met vaste urls.
#   - wat al getoond is, blijft op zijn plaats;
#   - een nieuwe zaak komt op een willekeurige plek in het nog niet getoonde deel;
#   - een zaak die uit de pool valt, verdwijnt uit het nog niet getoonde deel;
#   - is een ronde bijna op, dan komt er een nieuwe achter, met de zaken die op
#     het einde van de vorige ronde stonden achteraan, zodat niets kort na elkaar
#     terugkomt.
# Het rooster ligt minstens ONTDEK_VOORUIT dagen vooruit, zodat de pagina ook
# zonder nieuwe bouw elke dag iets anders toont.

ONTDEK_PER_DAG = 6
ONTDEK_RUST = 30        # dagen tussen het einde van een ronde en een herhaling
ONTDEK_VOORUIT = 45     # dagen die het rooster minstens vooruit ligt


def vandaag_be():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo('Europe/Brussels')).date()
    except Exception:
        return datetime.date.today()


def haal_vorige_start():
    """De live start.json met de roosters van de vorige bouw. Lukt dat niet, dan
    begint het rooster opnieuw: jammer, maar geen reden om de publicatie te stoppen."""
    if os.environ.get('ROOSTER_BESTAND'):         # enkel om lokaal te testen
        p = Path(os.environ['ROOSTER_BESTAND'])
        return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
    nonce = datetime.datetime.now(datetime.timezone.utc).timestamp()
    req = urllib.request.Request(f'{ORIGIN}/data/start.json?bouw={nonce}',
                                 headers={'Cache-Control': 'no-cache',
                                          'User-Agent': 'KroegEnKaraf-publicatie/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except (OSError, ValueError, urllib.error.HTTPError) as exc:
        print(f'  LET OP: vorige roosters niet op te halen ({exc}); ze beginnen opnieuw.')
        return {}


def ontdek_rooster(pool, vorig, vandaag, per=ONTDEK_PER_DAG, rust=ONTDEK_RUST,
                   vooruit=ONTDEK_VOORUIT, naam='ontdek'):
    """pool: de ID's die vandaag in aanmerking komen. Geeft het nieuwe rooster:
    {'start': datum, 'offset': n, 'rondes': [[id, ...], ...]}. Op dag d toont de
    pagina de zes ID's vanaf plek (d - start) * 6 - offset in de aaneengeschakelde
    rondes. Met per=1 werkt het ook voor de tegel Laatste ronde."""
    rnd = random.Random(f'{naam}-{vandaag.isoformat()}')
    in_pool = set(pool)
    rondes, start, offset, p = [], vandaag, 0, 0
    try:
        if vorig:
            start = datetime.date.fromisoformat(vorig['start'])
            offset = int(vorig.get('offset', 0))
            rondes = [[str(i) for i in r] for r in vorig['rondes'] if isinstance(r, list)]
            p = (vandaag - start).days * per - offset
    except (KeyError, TypeError, ValueError):
        rondes = []
    if not rondes or p < 0:
        rondes, start, offset, p = [], vandaag, 0, 0

    # afgewerkte rondes weg (de laatste houden we als geheugen voor de rust)
    vorige_staart = []
    while rondes and p >= len(rondes[0]):
        vorige_staart = rondes[0]
        p -= len(rondes[0])
        offset += len(rondes[0])
        rondes.pop(0)

    # niet getoonde plekken opkuisen; het getoonde deel van de huidige ronde blijft staan
    if rondes:
        rondes[0] = rondes[0][:p] + [i for i in rondes[0][p:] if i in in_pool]
        rondes[1:] = [[i for i in r if i in in_pool] for r in rondes[1:]]
        rondes = [rondes[0]] + [r for r in rondes[1:] if r]

    # nieuwe zaken op een willekeurige plek in het nog niet getoonde deel; niet in
    # de zes van vandaag, die heeft een bezoeker misschien al gezien. Ook in de
    # rondes die al klaarliggen, daar in de tweede helft, zodat een zaak die laat in
    # deze ronde valt niet meteen vooraan in de volgende terugkomt.
    bekend = {i for r in rondes for i in r}
    for i in sorted(in_pool - bekend):
        if not rondes:
            break
        r0 = rondes[0]
        laagste = min(len(r0), p + per)
        r0.insert(rnd.randint(laagste, len(r0)), i)
        for r in rondes[1:]:
            r.insert(rnd.randint(len(r) // 2, len(r)), i)

    def nieuwe_ronde(laatste):
        rij = sorted(in_pool)
        rnd.shuffle(rij)
        staart = min(rust * per, len(rij) // 2)
        weg = set(laatste[-staart:]) if laatste and staart else set()
        return [i for i in rij if i not in weg] + [i for i in rij if i in weg]

    if not rondes and in_pool:
        rondes = [nieuwe_ronde(vorige_staart)]
        if vorige_staart:          # de pagina begint vandaag aan deze ronde
            start, offset, p = vandaag, 0, 0
    while in_pool and len(rondes[0]) - p + sum(len(r) for r in rondes[1:]) < vooruit * per:
        rondes.append(nieuwe_ronde(rondes[-1]))
    return {'start': start.isoformat(), 'offset': offset, 'rondes': rondes}


def schrijf_start(data):
    """data/start.json: wat de startpagina nodig heeft, zonder de hele zaken.json
    van een megabyte. De pool van Ontdek deze cafés (zie ontdek_pool) met naam, plaats, foto en beschrijving, en de aantallen
    per provincie. Alleen de eerste alinea van de beschrijving gaat mee; de
    pagina haalt er zelf de eerste zin uit."""
    per_id = {d.get('id'): d for d in data if d.get('id')}
    zaken = []
    for i in ontdek_pool(data):
        d = per_id[i]
        z = {k: d[k] for k in ('id', 'n', 'g', 'p', 't', 's', 'u', 'foto', 'k') if d.get(k)}
        if d.get('i'):
            # de pagina toont alleen de eerste zin (max. 160 tekens); meer hoeft niet mee
            z['i'] = d['i'].split('\n')[0][:240]
        zaken.append(z)
    open_ = [d for d in data if d.get('s') != 'Gesloten']
    provincies = {}
    for d in open_:
        provincies[d['p']] = provincies.get(d['p'], 0) + 1
    vorig = haal_vorige_start()
    ronde = laatste_ronde(data, per_id, open_)
    vandaag = vandaag_be()
    # minstens drie maanden dicht, zoals de pagina het telt
    j, m = divmod(vandaag.year * 12 + vandaag.month - 1 - 3, 12)
    grens = datetime.date(j, m + 1, min(vandaag.day, 28))
    start = {
        'aantal': len(data), 'open': len(open_),
        'gesloten': len(data) - len(open_),
        'zonder_ligging': sum(1 for d in open_ if 'lat' not in d),
        'provincies': sorted(provincies.items(), key=lambda x: sleutel(x[0])),
        'zaken': zaken, 'ronde': ronde,
        'nieuw': pas_open(per_id),
        'binnenkort': binnenkort(data),
        'rooster': ontdek_rooster([z['id'] for z in zaken if z.get('s') == 'Geverifieerd' and z.get('u') and z.get('i')],
                                  (vorig or {}).get('rooster'), vandaag),
        'ronderooster': ontdek_rooster([z['id'] for z in ronde if z.get('u') and sluiting_einde(z.get('z')) <= grens],
                                       (vorig or {}).get('ronderooster'), vandaag, per=1, naam='ronde')}
    (SITE / 'data/start.json').write_text(
        json.dumps(start, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return start


def schrijf_plaatsen(data):
    """data/plaatsen.json: elke plaats uit de gids (deelgemeente en hoofdgemeente)
    met het midden van haar zaken, voor Mijn plek en de suggesties in de zoekzin op
    de startpagina. Zelfde berekening als bouwPlaatsen in gemeen.js: de mediaan van
    de zaken met een ligging."""
    def mediaan(xs):
        xs = sorted(xs)
        m = len(xs) // 2
        return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2
    punten = {}
    for d in data:
        if 'lat' not in d or not d.get('g'):
            continue
        punten.setdefault(d['g'], []).append((d['lat'], d['lon']))
        hoofd = re.search(r'\(([^)]+)\)\s*$', d['g'])
        if hoofd:
            punten.setdefault(hoofd.group(1).strip(), []).append((d['lat'], d['lon']))
    rij = sorted(([label, round(mediaan([p[0] for p in pts]), 4), round(mediaan([p[1] for p in pts]), 4)]
                  for label, pts in punten.items()), key=lambda x: sleutel(x[0]))
    (SITE / 'data/plaatsen.json').write_text(
        json.dumps(rij, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'plaatsen voor de zoekzin: {len(rij)}')


def binnenkort(data):
    """De zaken met een aangekondigde opening voor het blok Nieuw en binnenkort op de
    startpagina. Welke er vandaag in vallen (90 dagen vooruit, 30 dagen na de datum)
    beslist de pagina zelf, zodat het blok ook zonder nieuwe bouw klopt."""
    uit = []
    for d in data:
        if not opening(d) or not d.get('u'):
            continue
        z = {k: d[k] for k in ('id', 'n', 'g', 'p', 'u', 'foto', 'k', 'op') if d.get(k)}
        if d.get('i'):
            z['i'] = d['i'].split('\n')[0][:240]
        uit.append(z)
    return sorted(uit, key=lambda z: z['op'])


def pas_open(per_id):
    """De pool van de tegel Pas open (assets/nieuwopen.json): zaken die recent
    (her)openden, met de maand en of het om een nieuw of een heropend café gaat.
    Alleen zaken die nog geverifieerd zijn en een eigen pagina hebben gaan mee;
    welke binnen de voorbije twaalf maanden vallen, beslist de pagina zelf, zodat
    de tegel ook zonder nieuwe bouw niet veroudert."""
    pad = SITE / 'assets/nieuwopen.json'
    if not pad.exists():
        return []
    uit = []
    for r in json.loads(pad.read_text(encoding='utf-8')).get('zaken', []):
        d = per_id.get(r.get('id'))
        if not re.fullmatch(r'\d{4}-\d{2}', r.get('sinds') or '') or r.get('soort') not in ('nieuw', 'heropend'):
            print(f'  LET OP: nieuwopen.json heeft een onvolledige regel: {r}')
            continue
        if not d:
            print(f'  LET OP: nieuwopen.json noemt {r["id"]}, maar die zaak staat niet (meer) in de lijst.')
            continue
        if d.get('s') != 'Geverifieerd' or not d.get('u'):
            continue
        z = {k: d[k] for k in ('id', 'n', 'g', 'p', 'u', 'foto', 'k') if d.get(k)}
        if d.get('i'):
            z['i'] = d['i'].split('\n')[0][:240]
        z['sinds'], z['soort'] = r['sinds'], r['soort']
        uit.append(z)
    return sorted(uit, key=lambda z: z['sinds'], reverse=True)


def sluiting_einde(z):
    """Het einde van "Gesloten op": een datum, een maand of alleen een jaar telt
    vanaf het einde ervan (zoals sluiting() in start.js)."""
    m = re.match(r'(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?', z or '')
    if not m:
        return datetime.date(1970, 1, 1)
    j, mnd, dag = int(m[1]), m[2] and int(m[2]), m[3] and int(m[3])
    if dag:
        return datetime.date(j, mnd, dag)
    if mnd:
        return (datetime.date(j + mnd // 12, mnd % 12 + 1, 1) - datetime.timedelta(days=1))
    return datetime.date(j, 12, 31)


def laatste_ronde(data, per_id, open_):
    """De pool van de tegel Laatste ronde (assets/laatsteronde.json): gesloten
    zaken met hun verhaal, de link om een oude foto in te sturen en het dichtste
    café dat nog open is, als dat binnen 5 km ligt. Welke zaak vandaag aan de
    beurt is en of ze al lang genoeg dicht is, beslist de pagina zelf."""
    pad = SITE / 'assets/laatsteronde.json'
    if not pad.exists():
        return []
    met_ligging = [d for d in open_ if 'lat' in d and seizoenslabel(d) != 'Nu buiten seizoen']
    uit = []
    for i in json.loads(pad.read_text(encoding='utf-8')).get('ids', []):
        d = per_id.get(i)
        if d is None or d.get('s') != 'Gesloten' or not d.get('i'):
            continue
        z = {k: d[k] for k in ('id', 'n', 'g', 'p', 't', 'u', 'z', 'foto', 'k') if d.get(k)}
        z['i'] = d['i'].split('\n')[0][:600]
        gem = d.get('g', '')
        z['oproep'] = f'/{d["u"]}/#foto'
        if 'lat' in d and met_ligging:
            afst, buur = min(((km((d['lat'], d['lon']), (b['lat'], b['lon'])), b) for b in met_ligging),
                             key=lambda x: (x[0], x[1].get('s') != 'Geverifieerd'))
            if afst <= 5:
                # "10 m" leest vreemd: vaak is het de buur of de opvolger op hetzelfde plein
                z['buur'] = {'n': buur['n'], 'g': buur.get('g', ''), 'u': buur['u'],
                             'a': 'een paar stappen verder' if afst < .06 else afstand_tekst(afst)}
        uit.append(z)
    return uit


# ---- alles samen -------------------------------------------------------------

def main():
    pad = SITE / 'data/zaken.json'
    if not pad.exists():
        sys.exit('STOP: site/data/zaken.json ontbreekt; draai eerst publiceer.py.')
    data = json.loads(pad.read_text(encoding='utf-8'))
    for f in ('Archivo.ttf', 'Petrona.ttf'):
        if not (FONTS / f).exists():
            sys.exit(f'STOP: lettertype {f} ontbreekt in scripts/fonts.')

    register = haal_register()
    if register is None:
        print('  LET OP: nog geen register met vaste urls gevonden; alle urls zijn nieuw.')
    elif register.get('schema') != 1:
        sys.exit('STOP: onbekend formaat van het register met vaste urls.')
    weg = ken_urls_toe(data, register)
    voeg_inzendingen_toe(data)
    voeg_externe_fotos_toe(data)

    VERHALEN.update(laad_verhalen())
    gemeenten = laad_gemeenten(data)
    GEMEENTE_URL.update({k: f'/{g["u"]}/' for k, g in gemeenten.items()})
    provincies = laad_provincies(data)
    PROVINCIE_URL.update({sleutel(p): f'/{pv["u"]}/' for p, pv in provincies.items()})

    shutil.rmtree(SITE / 'cafe', ignore_errors=True)
    shutil.rmtree(SITE / 'gemeente', ignore_errors=True)
    shutil.rmtree(SITE / 'provincie', ignore_errors=True)
    buren = zoek_buren(data)
    kaartjes = Kaartjes()
    for d in data:
        map_ = SITE / d['u']
        map_.mkdir(parents=True, exist_ok=True)
        (map_ / 'index.html').write_text(pagina(d, buren.get(d['u'], [])), encoding='utf-8')
        kaartjes.maak(d, map_ / 'deel.jpg')
    for g in gemeenten.values():
        map_ = SITE / g['u']
        map_.mkdir(parents=True, exist_ok=True)
        (map_ / 'index.html').write_text(gemeente_pagina(g), encoding='utf-8')
        kaartjes.maak({'n': f'Cafés in {g["naam"]}', 't': 'Gemeente', 'g': g['leden'][0].get('p', '')},
                      map_ / 'deel.jpg')
    if gemeenten:
        (SITE / 'gemeenten.html').write_text(gemeenten_overzicht(gemeenten), encoding='utf-8')
        kaartjes.maak({'n': 'Cafés per gemeente', 't': 'Gemeenten', 'g': f'{len(gemeenten)} gemeenten'},
                      SITE / 'gemeente' / 'deel.jpg')
    print(f"gemeentepagina's: {len(gemeenten)} plus het overzicht /gemeenten")
    for pv in provincies.values():
        map_ = SITE / pv['u']
        map_.mkdir(parents=True, exist_ok=True)
        (map_ / 'index.html').write_text(provincie_pagina(pv, provincies), encoding='utf-8')
        n_open = sum(d.get('s') != 'Gesloten' for d in pv['leden'])
        kaartjes.maak({'n': provincie_titel(pv['naam']), 't': 'Provincie',
                       'g': f'{n_open} {"café" if n_open == 1 else "cafés"}'}, map_ / 'deel.jpg')
    print(f"provinciepagina's: {len(provincies)}")
    # De lijst wordt in de browser getekend. Wie geen script uitvoert (of een crawler
    # die niet wacht) ziet in de oorspronkelijke html toch rechtstreekse links.
    pad_lijst = SITE / 'lijst.html'
    if pad_lijst.exists():
        t = pad_lijst.read_text(encoding='utf-8')
        # alle artikels uit oppad.json, het recentste eerst
        links = [f'<a href="{e(a["url"])}">{e(a["titel"].rstrip("."))}</a>' for a in A.ordenen(A.laad(SITE))]
        lees = (' Of lees ' + (', '.join(links[:-1]) + ' of ' if len(links) > 1 else '') + links[-1] + '.') if links else ''
        blok = (f'<p class="laden">Bekijk de <a href="/gemeenten">cafés per gemeente</a>.{lees}</p>') if gemeenten else ''
        t = t.replace('<!--gemeentelinks-->', blok)
        # welke hoofdgemeenten een eigen pagina hebben, zodat de plaatsnaam boven elke
        # groep in de lijst ernaar kan linken (gids.js); de sleutel is die van sleutel()
        kaart = json.dumps({k: g['u'] for k, g in gemeenten.items()},
                           ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
        t, n = re.subn(r'const GEMEENTEPAGINAS = \{[^<]*?\};',
                       lambda m: f'const GEMEENTEPAGINAS = {kaart};', t, count=1)
        if n != 1:
            print('  LET OP: GEMEENTEPAGINAS niet gevonden in lijst.html; de plaatsnamen in de '
                  'lijst linken dan alleen naar een zoekopdracht.')
        pad_lijst.write_text(t, encoding='utf-8')

    # zaken.json met de url erbij, register, sitemap, robots, doorverwijzingen
    with open(pad, 'w', encoding='utf-8') as fp:
        json.dump(data, fp, ensure_ascii=False, separators=(',', ':'))
    (SITE / REGISTER).write_text(json.dumps(nieuw_register(data, weg), ensure_ascii=False,
                                            separators=(',', ':')), encoding='utf-8')
    start_statisch(schrijf_start(data), provincies)
    schrijf_plaatsen(data)
    # Sitemap-index met drie delen, zodat Search Console per soort pagina toont wat
    # geindexeerd raakt. Cafepagina's alleen als ze open zijn en een echte Info hebben;
    # gesloten zaken blijven als archief bereikbaar via de gemeentepagina's.
    vast = ([f'{ORIGIN}/', f'{ORIGIN}/lijst', f'{ORIGIN}/kaart', f'{ORIGIN}/afspreken', f'{ORIGIN}/over', f'{ORIGIN}/voor-cafes', f'{ORIGIN}/oppad']
            + [ORIGIN + a['url'] for a in A.laad(SITE)])
    paginas = [(u, '') for u in vast] + ([(f'{ORIGIN}/gemeenten', '')] if gemeenten else [])
    gem = [(f'{ORIGIN}/{g["u"]}/', max((laatst_gewijzigd(d) for d in g['leden']), default=''))
           for g in gemeenten.values()]
    gem += [(f'{ORIGIN}/{pv["u"]}/', max((laatst_gewijzigd(d) for d in pv['leden']), default=''))
            for pv in provincies.values()]
    cafes = [(f'{ORIGIN}/{d["u"]}/', laatst_gewijzigd(d)) for d in data
             if d.get('s') != 'Gesloten' and not dun(d)]
    delen = [('sitemap-paginas.xml', paginas), ('sitemap-gemeenten.xml', gem), ('sitemap-cafes.xml', cafes)]
    for naam, items in delen:
        (SITE / naam).write_text(sitemap_bestand(items), encoding='utf-8')
    (SITE / 'sitemap.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + ''.join(f'<sitemap><loc>{ORIGIN}/{naam}</loc>'
                  + (f'<lastmod>{max(m for _, m in items)}</lastmod>' if any(m for _, m in items) else '')
                  + '</sitemap>\n' for naam, items in delen)
        + '</sitemapindex>\n', encoding='utf-8')
    n_dun = sum(dun(d) for d in data)
    print(f'sitemap: {len(paginas)} vaste pagina\'s, {len(gem)} gemeenten, {len(cafes)} cafes; '
          f'({len(provincies)} provincies inbegrepen); {n_dun} dunne cafepagina\'s met noindex (Info onder {DUN_WOORDEN} woorden)')
    (SITE / 'robots.txt').write_text(f'User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}/sitemap.xml\n',
                                     encoding='utf-8')
    artikels = A.ordenen(A.laad(SITE))
    (SITE / 'llms.txt').write_text(llms_tekst(data, gemeenten, provincies, artikels), encoding='utf-8')
    (SITE / 'feed.xml').write_text(feed_tekst(artikels), encoding='utf-8')
    regels = doorverwijzingen(data, weg)
    if len(regels) > 1900:
        print(f'  LET OP: {len(regels)} doorverwijzingen, Cloudflare aanvaardt er 2000.')
    (SITE / '_redirects').write_text('\n'.join(regels) + ('\n' if regels else ''), encoding='utf-8')

    kb = sum(p.stat().st_size for p in (SITE / 'cafe').rglob('*') if p.is_file()) / 1024
    print(f"cafepagina's: {len(data)} pagina's en deelkaartjes, samen {kb/1024:.1f} MB, "
          f'{len(weg)} oude urls doorverwezen')


if __name__ == '__main__':
    main()
