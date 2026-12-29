"""Ververst de site met de nieuwste csv en foto's en zet ze klaar voor wrangler.

Uitgangspunt is de map site/, een kopie van de repo sterreman/kroegenkaraf. Die
bevat de pagina's, de css, de javascript en leaflet. Dit script raakt daar niets
van aan; het vervangt alleen data/zaken.json, bouwt de map fotos/ opnieuw op en
zet de datum in de voettekst goed.

Zo blijft het werk verdeeld: het uitzicht van de site verandert via GitHub, de
inhoud verandert elke nacht vanzelf.

Nodig in de werkmap:  site/ (de kloon), cafes_100_jaar_v11.csv, fotos/
Daarna:               npx wrangler deploy
"""
import csv, datetime, json, os, re, shutil, sys, unicodedata
from PIL import Image, ImageOps
from zoneinfo import ZoneInfo
import math

CSV   = 'cafes_100_jaar_v11.csv'
FOTOS = 'fotos'
SITE  = 'site'

KLEIN_PX, KLEIN_Q = 92, 62      # miniatuur in de lijst, 46 css-pixels op 2x
GROOT_PX, GROOT_Q = 1100, 58    # het beeld in het opengeklapte kaartje
GROOT_MAX_H = 900

MAANDEN = ('januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli',
           'augustus', 'september', 'oktober', 'november', 'december')


def vandaag():
    d = datetime.datetime.now(ZoneInfo('Europe/Brussels')).date()
    return f'{d.day} {MAANDEN[d.month - 1]} {d.year}'


def slug(t):
    t = unicodedata.normalize('NFD', t.lower())
    t = ''.join(c for c in t if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-z0-9]+', '', t)


def sociaal(v, host):
    v = (v or '').strip()
    if not v:
        return ''
    if v.startswith(('http://', 'https://')):
        return v
    if '/' in v or '.' in v:
        return 'https://' + v.lstrip('/')
    return 'https://' + host + '/' + v.lstrip('@')


def website(v):
    """Eigen site van de zaak. Alleen http(s); losse invoer krijgt https:// ervoor."""
    v = (v or '').strip()
    if not v or ' ' in v:
        return ''
    if not v.startswith(('http://', 'https://')):
        v = 'https://' + v.lstrip('/')
    return v if '.' in v.split('/')[2] else ''


VOOR = ('cafe', 'cafee', 'eetcafe', 'eetkafee', 'kafee', 'taverne', 'herberg',
        'bistro', 'brasserie', 'de', 'den', 'het', 't', 'in', 'bij', 'oud', 'oude',
        'the', 'le', 'la', 'les', 'l')


def kern(naam):
    w = [x for x in re.split(r"[^A-Za-z0-9À-ſ]+", naam) if x]
    while w and slug(w[0]) in VOOR:
        w.pop(0)
    return slug(''.join(w)) or slug(naam)


def zoek_rij(fslug, rijen):
    """Welke zaak hoort bij dit fotobestand. Een bestandsnaam mag maar een
    plaatsnaam bevatten, anders blijft de foto liggen.

    Wat na de naam van de zaak overblijft in de bestandsnaam, moet leeg zijn of
    de (deel)gemeente van die zaak bevatten. Zo belandt SevenOaksLeuven.png niet
    bij Cafe 't Seven in Veldegem omdat "seven" toevallig in de bestandsnaam zit.

    Een naam tussen haakjes telt ook als naam: PerSempreHaacht.webp hoort bij
    De Ton (Per Sempre). Past er dan nog niets, dan mag de bestandsnaam het
    begin van de naam zijn, op voorwaarde dat de plaats erin staat en er in die
    plaats maar een zaak zo begint: ViaViaMechelen.webp hoort bij ViaVia Joker
    Reiscafe in Mechelen."""
    def plaatsen(r):
        return [slug(x) for x in re.split(r'[()]', r['Gemeente']) if len(slug(x)) >= 4]

    def namen(r):
        naam = r['Naam']
        zonder = re.sub(r'\([^)]*\)', ' ', naam).strip()
        stukken = [slug(naam), kern(naam), slug(zonder), kern(zonder)]
        stukken += [slug(x) for x in re.findall(r'\(([^)]*)\)', naam)]
        return [s for s in dict.fromkeys(stukken) if len(s) >= 4 or s == slug(naam)]

    def past(r):
        for stuk in namen(r):
            if stuk and stuk in fslug:
                rest = re.sub(r'\d+$', '', fslug.replace(stuk, '', 1))
                if not rest or any(p in rest for p in plaatsen(r)):
                    return True
        return False

    def begint(r):
        for p in plaatsen(r):
            if p in fslug:
                rest = re.sub(r'\d+$', '', fslug.replace(p, '', 1))
                if len(rest) >= 5 and any(s.startswith(rest) for s in namen(r)):
                    return True
        return False

    kand = [r for r in rijen if past(r)]
    if not kand:
        kand = [r for r in rijen if begint(r)]
    if len(kand) <= 1:
        return (kand[0] if kand else None), kand
    exact = [r for r in kand if slug(r['Naam']) == fslug]
    if len(exact) == 1:
        return exact[0], kand
    op_plaats = [r for r in kand if any(p in fslug for p in plaatsen(r))]
    return (op_plaats[0] if len(op_plaats) == 1 else None), kand


# ---- controle vooraf ---------------------------------------------------------
for pad, wat in ((SITE, 'de kloon van de repo'), (CSV, 'de csv')):
    if not os.path.exists(pad):
        sys.exit(f'STOP: {pad} ontbreekt ({wat}). Niets gepubliceerd.')
for pagina in ('index.html', 'lijst.html', 'kaart.html'):
    if not os.path.exists(f'{SITE}/{pagina}'):
        sys.exit(f'STOP: {SITE}/{pagina} ontbreekt. Is de kloon wel gelukt? '
                 'Niets gepubliceerd.')
shutil.rmtree(f'{SITE}/.git', ignore_errors=True)   # nooit meepubliceren

with open(CSV, encoding='utf-8-sig', newline='') as fp:
    reader = csv.DictReader(fp, strict=True)
    required = {'Naam', 'Gemeente', 'Provincie', 'Status', 'Soort'}
    missing = required - set(reader.fieldnames or [])
    if missing:
        sys.exit('STOP: csv mist verplichte kolommen: ' + ', '.join(sorted(missing)))
    rows = list(reader)
for number, row in enumerate(rows, 2):
    if None in row or any(v is None for v in row.values()):
        sys.exit(f'STOP: csv-rij {number} heeft een verkeerd aantal velden.')
    if not all((row.get(k) or '').strip() for k in ('Naam', 'Provincie')):
        sys.exit(f'STOP: csv-rij {number} mist Naam of Provincie.')
    if not (row.get('Gemeente') or '').strip() and row['Status'].strip() != 'Te checken':
        sys.exit(f'STOP: csv-rij {number} mist Gemeente en staat niet op Te checken.')
    la, lo = (row.get('Latitude') or '').strip(), (row.get('Longitude') or '').strip()
    if bool(la) != bool(lo):
        sys.exit(f'STOP: csv-rij {number} heeft een onvolledig coordinatenpaar.')
    if la:
        try:
            lat, lon = float(la), float(lo)
            assert math.isfinite(lat) and math.isfinite(lon)
            assert -90 <= lat <= 90 and -180 <= lon <= 180
        except (ValueError, AssertionError):
            sys.exit(f'STOP: csv-rij {number} heeft ongeldige coordinaten.')
if not os.path.isdir(FOTOS):
    sys.exit('STOP: fotomap ontbreekt.')
if len(rows) < 100:
    sys.exit(f'STOP: de csv bevat maar {len(rows)} rijen, dat klopt niet. '
             'Niets gepubliceerd.')

# Er werken ook andere handen in dit bestand, dus vertrouw de vorm niet blind.
KERN = ('Naam', 'Gemeente', 'Provincie')
VERWACHT = KERN + ('ID', 'Adres', 'Facebook', 'Instagram', 'Website', 'Soort', 'Info', 'Kort', 'Status',
                   'Gesloten op', 'Datum toegevoegd', 'Geverifieerd op',
                   'Latitude', 'Longitude', 'Tags')
kolommen = list(rows[0].keys())
ontbreekt = [k for k in KERN if k not in kolommen]
if ontbreekt:
    sys.exit(f'STOP: de csv mist de kolom(men) {", ".join(ontbreekt)}. Is het wel '
             f'een komma-gescheiden bestand? Gevonden kolommen: {kolommen[:6]}. '
             'Niets gepubliceerd.')
for k in VERWACHT:
    if k not in kolommen:
        print(f'  LET OP: de kolom {k} ontbreekt in de csv, dat veld blijft leeg')
for k in kolommen:
    if k and k not in VERWACHT and k != 'Notitie':
        print(f'  LET OP: onbekende kolom {k} in de csv, die gaat niet mee')

# Alleen de afgesproken categorieën; onbekende labels stoppen de publicatie.
from taxonomy import CATEGORIES, parse_tags
soorten = {(r.get('Soort') or '').strip() for r in rows}
ongeldig = sorted(soorten - set(CATEGORIES))
if ongeldig:
    sys.exit(f'STOP: ongeldige categorielabels: {ongeldig}.')
for number, row in enumerate(rows, 2):
    try:
        parse_tags(row.get('Tags', ''))
    except ValueError as error:
        sys.exit(f'STOP: tags op csv-rij {number}: {error}')
STATUSSEN = {'Geverifieerd', 'Te checken', 'Gesloten'}
vreemd_status = sorted({(r.get('Status') or '').strip() for r in rows} - STATUSSEN)
if vreemd_status:
    sys.exit(f'STOP: ongeldige Status {vreemd_status}.')
# Elke zaak heeft een vast ID (KK00001, ...), toegekend door merge_toevoegingen.py.
ids = [(r.get('ID') or '').strip() for r in rows]
dubbele_ids = sorted({i for i in ids if i and ids.count(i) > 1})
if dubbele_ids:
    print(f'  LET OP: dubbele ID\'s in de csv: {dubbele_ids[:10]}')
zonder_id = sum(not i for i in ids)
if zonder_id and 'ID' in kolommen:
    print(f'  LET OP: {zonder_id} zaken hebben nog geen ID.')
zonder_gemeente = sum(not (r.get('Gemeente') or '').strip() for r in rows)
if zonder_gemeente:
    print(f'  LET OP: {zonder_gemeente} zaken met status Te checken hebben nog geen gemeente.')
print(f'{len(soorten - {""})} categorieën uit de CSV beschikbaar in lijst en kaart.')

# ---- controle op de coordinaten ----------------------------------------------
# Coordinaten worden ook door andere hulpmiddelen ingevuld. Een verkeerd getal
# valt in een tabel niet op maar op een kaart wel, dus we kijken naar de drie
# soorten fouten die zich in de praktijk voordoen.
VLAAMS = {'Antwerpen', 'Oost-Vlaanderen', 'West-Vlaanderen', 'Vlaams-Brabant',
          'Limburg', 'Brussel'}
VL_BOX = (2.50, 5.95, 50.65, 51.55)      # lengte min/max, breedte min/max

punten = {}
buiten, grof = [], []
for r in rows:
    la, lo = (r.get('Latitude') or '').strip(), (r.get('Longitude') or '').strip()
    if not la or not lo:
        continue
    try:
        laf, lof = float(la), float(lo)
    except ValueError:
        buiten.append((r, la, lo, 'geen getal'))
        continue
    prov = (r.get('Provincie') or '').strip()
    if prov in VLAAMS and not (VL_BOX[0] <= lof <= VL_BOX[1]
                               and VL_BOX[2] <= laf <= VL_BOX[3]):
        buiten.append((r, la, lo, f'ligt buiten Vlaanderen maar staat als {prov}'))
    # Weinig cijfers na de komma betekent een ruwe schatting, geen echt adres.
    if min(len(la.partition('.')[2]), len(lo.partition('.')[2])) < 4:
        grof.append((r, la, lo))
    punten.setdefault((round(laf, 5), round(lof, 5)), []).append(r)

for r, la, lo, waarom in buiten:
    print(f'  LET OP: {r["Naam"]}, {r["Gemeente"]} ({la}, {lo}) {waarom}')
for r, la, lo in grof:
    print(f'  LET OP: {r["Naam"]}, {r["Gemeente"]} heeft een grove coordinaat '
          f'({la}, {lo}), dat is eerder het dorp dan het adres')
# Zaken op hetzelfde adres (een café en zijn opvolger, of twee zaken in een pand)
# horen op hetzelfde punt; alleen verschillende adressen op een punt zijn verdacht.
def adres_sleutel(r):
    return slug(r.get('Adres') or ''), slug(r.get('Gemeente') or '')


stapels = {k: v for k, v in punten.items() if len(v) > 1
           and (len({adres_sleutel(r) for r in v}) > 1 or not adres_sleutel(v[0])[0])}
for (la, lo), rs in sorted(stapels.items(), key=lambda x: -len(x[1])):
    print(f'  LET OP: {len(rs)} zaken staan op exact ({la}, {lo}): '
          + ', '.join(f'{r["Naam"]} ({r["Gemeente"]})' for r in rs)
          + '')
# ---- foto's ------------------------------------------------------------------
shutil.rmtree(f'{SITE}/{FOTOS}', ignore_errors=True)
os.makedirs(f'{SITE}/{FOTOS}', exist_ok=True)
koppeling, twijfel, stuk, fotobytes = {}, [], [], 0
def fotovolgorde(naam):
    """DeKroon.jpg voor DeKroon-2.jpg voor DeKroon-10.jpg."""
    stam = os.path.splitext(naam)[0]
    m = re.match(r'^(.*?)(?:-(\d+))?$', stam)
    return (m.group(1).lower(), int(m.group(2) or 1), naam)


for naam in sorted(os.listdir(FOTOS), key=fotovolgorde) if os.path.isdir(FOTOS) else []:
    stam, ext = os.path.splitext(naam)
    if naam.startswith('.') or ext.lower() not in ('.jpg', '.jpeg', '.png', '.webp', '.avif'):
        continue
    try:
        im = ImageOps.exif_transpose(Image.open(os.path.join(FOTOS, naam)))
        im.load()
    except Exception as e:
        stuk.append(f'{naam} (niet te openen: {e})')
        continue
    r, kand = zoek_rij(slug(stam), rows)
    if r is None:
        twijfel.append((naam, kand))
        continue
    # Meerdere foto's per zaak mogen: de eerste (alfabetisch) is de hoofdfoto met
    # een miniatuur voor de lijst, de volgende krijgen -2, -3, ... en verschijnen
    # in de carrousel op de pagina van de zaak. Geef ze op Drive dus een naam als
    # DeKroonLommel.jpg, DeKroonLommel-2.jpg, ...
    basis = slug(r['Naam']) + '-' + slug(r['Gemeente'].split(' (')[0])
    reeks = koppeling.setdefault(id(r), [])
    naar = basis if not reeks else f'{basis}-{len(reeks) + 1}'
    if os.path.exists(f'{SITE}/{FOTOS}/{naar}.avif'):
        sys.exit(f'STOP: dubbele fotobestemming: {naar}.')
    if not reeks:
        ImageOps.fit(im, (KLEIN_PX, KLEIN_PX), Image.LANCZOS).convert('RGB').save(
            f'{SITE}/{FOTOS}/{naar}-klein.avif', 'AVIF', quality=KLEIN_Q)
        fotobytes += os.path.getsize(f'{SITE}/{FOTOS}/{naar}-klein.avif')
    groot = im.copy()
    groot.thumbnail((GROOT_PX, GROOT_MAX_H), Image.LANCZOS)
    groot.convert('RGB').save(f'{SITE}/{FOTOS}/{naar}.avif', 'AVIF', quality=GROOT_Q)
    fotobytes += os.path.getsize(f'{SITE}/{FOTOS}/{naar}.avif')
    reeks.append(naar)

if stuk:
    sys.exit('STOP: onleesbare foto’s: ' + '; '.join(stuk))

# ---- aangekondigde opening uit de Notitie --------------------------------------
# Een zaak die nog moet openen staat op Te checken met een regel in haar Notitie:
# "Opent: 2027-01-08" (dag bekend) of "Opent: 2027-02" (alleen de maand). Alleen
# die datum gaat naar de site, als 'op'; de rest van de Notitie blijft intern.
# Wat de site ermee toont (label, startpagina) hangt af van de status en de datum.
OPENT = re.compile(r'(?<![\w-])opent\s*:\s*(\d{4})-(\d{1,2})(?:-(\d{1,2}))?\b', re.I)
# Een mislukte poging: "Opent: begin 2027" of "opent: 1/2". Een gewone zin met
# "... apart opent: dat wijst op ..." is er geen.
OPENT_POGING = re.compile(r'(?<![\w-])(?:Opent\s*:|opent\s*:\s*\d)')


def opent(r, number):
    notitie = r.get('Notitie') or ''
    m = OPENT.search(notitie)
    if not m:
        if OPENT_POGING.search(notitie):
            print(f'  LET OP: csv-rij {number} noemt Opent: in de Notitie, maar niet als '
                  f'"Opent: JJJJ-MM" of "Opent: JJJJ-MM-DD"; niet meegenomen.')
        return ''
    jaar, maand, dag = int(m[1]), int(m[2]), m[3] and int(m[3])
    try:
        datetime.date(jaar, maand, dag or 1)
    except ValueError:
        print(f'  LET OP: csv-rij {number} heeft een ongeldige datum bij Opent:.')
        return ''
    if (r.get('Status') or '').strip() == 'Gesloten':
        print(f'  LET OP: csv-rij {number} is Gesloten maar heeft nog Opent: in de Notitie; genegeerd.')
        return ''
    return f'{jaar}-{maand:02d}' + (f'-{dag:02d}' if dag else '')


# ---- eerste bezoekersfoto uit de Notitie --------------------------------------
# Bezoekersfoto's staan in de volgorde waarin ze binnenkwamen. Een regel
# "Eerste foto: 852228-3" in de Notitie zet de foto met die code (het stuk
# achteraan de bestandsnaam in Drive) vooraan; cafepaginas.py doet de rest.
EERSTE_FOTO = re.compile(r'(?<![\w-])eerste foto\s*:\s*([0-9a-f]{6}(?:-\d+)?)\b', re.I)


def eerste_foto(r):
    m = EERSTE_FOTO.search(r.get('Notitie') or '')
    return m.group(1).lower() if m else ''


# ---- zaken.json --------------------------------------------------------------
data = []
for number, r in enumerate(rows, 2):
    v_ = lambda k: (r.get(k) or '').strip()
    d = {'id': v_('ID'), 'n': v_('Naam'), 'g': v_('Gemeente'), 'p': v_('Provincie'),
         'a': v_('Adres'), 't': v_('Soort'), 'i': v_('Info'), 'k': v_('Kort'),
         'tags': parse_tags(r.get('Tags', '')),
         's': v_('Status'), 'z': v_('Gesloten op'),
         'd': v_('Datum toegevoegd'), 'v': v_('Geverifieerd op'),
         'fb': sociaal(r.get('Facebook'), 'www.facebook.com'),
         'ig': sociaal(r.get('Instagram'), 'www.instagram.com'),
         'w': website(r.get('Website')),
         'op': opent(r, number),
         'fe': eerste_foto(r)}
    for kol, sleutel in (('Latitude', 'lat'), ('Longitude', 'lon')):
        v = (r.get(kol) or '').strip()
        if v:
            try:
                d[sleutel] = round(float(v), 6)
            except ValueError:
                pass
    if id(r) in koppeling:
        d['foto'] = koppeling[id(r)][0]
        if len(koppeling[id(r)]) > 1:
            d['fotos'] = [{'f': f} for f in koppeling[id(r)]]
    data.append({k: v for k, v in d.items() if v not in ('', None)})

os.makedirs(f'{SITE}/data', exist_ok=True)
with open(f'{SITE}/data/zaken.json', 'w', encoding='utf-8') as fp:
    json.dump(data, fp, ensure_ascii=False, separators=(',', ':'))

# ---- Pas open uit de Notitie --------------------------------------------------
# Een zaak komt in de tegel Pas open met een regel in haar Notitie, bv.
# "Pas open: 2026-10 heropend" of "Pas open: 2026-05 nieuw". Zo kunnen de runs die
# alleen in de csv werken de tegel vullen. assets/nieuwopen.json blijft gelden voor
# wat er al met de hand in stond; bij dezelfde ID wint de Notitie. Alleen de kopie
# in site/ wordt aangepast, de repo blijft onaangeroerd.
PAS_OPEN = re.compile(r'pas open\s*:\s*(\d{4})-(\d{1,2})\s+(nieuw|heropend)\b', re.I)
# Een mislukte poging: "Pas open: oktober 2026" of "Pas open 2026-10". Een werknotitie
# als "geen Pas open: overname zonder sluiting" of "pas open sinds de zomer" is er geen.
PAS_OPEN_POGING = re.compile(r'(?<!geen )\bpas open\s*(?::|\d)', re.I)
uit_notitie = {}
for number, r in enumerate(rows, 2):
    notitie = r.get('Notitie') or ''
    m = PAS_OPEN.search(notitie)
    if not m and not PAS_OPEN_POGING.search(notitie):
        continue
    zid = (r.get('ID') or '').strip()
    if not m or not zid:
        print(f'  LET OP: csv-rij {number} noemt Pas open in de Notitie, maar niet als '
              f'"Pas open: JJJJ-MM nieuw|heropend" of zonder ID; niet meegenomen.')
        continue
    jaar, maand, soort = m[1], int(m[2]), m[3].lower()
    if not 1 <= maand <= 12:
        print(f'  LET OP: csv-rij {number} heeft een ongeldige maand bij Pas open.')
        continue
    uit_notitie[zid] = {'id': zid, 'sinds': f'{jaar}-{maand:02d}', 'soort': soort}
pad_no = f'{SITE}/assets/nieuwopen.json'
try:
    nieuwopen = json.load(open(pad_no, encoding='utf-8'))
except (OSError, ValueError):
    nieuwopen = {}
hand = [z for z in nieuwopen.get('zaken', []) if z.get('id') not in uit_notitie]
nieuwopen['zaken'] = list(uit_notitie.values()) + hand
with open(pad_no, 'w', encoding='utf-8') as fp:
    json.dump(nieuwopen, fp, ensure_ascii=False, indent=1)
print(f'Pas open: {len(uit_notitie)} zaken uit de Notitie, {len(hand)} uit assets/nieuwopen.json.')

# ---- datum en aantal in de pagina's ------------------------------------------
open_zaken = sum(1 for d in data if d.get('s') != 'Gesloten')
for pagina in ('index.html', 'lijst.html', 'kaart.html'):
    p = f'{SITE}/{pagina}'
    t = open(p, encoding='utf-8').read()
    t = t.replace('__DATUM__', vandaag()).replace('__AANTAL__', str(len(data)))
    t, n = re.subn(r'(const BIJGEWERKT = ")[^"]*(")', rf'\g<1>{vandaag()}\g<2>', t)
    if n != 1:
        print(f'  LET OP: de datum in {pagina} niet gevonden ({n} treffers), '
              'de voettekst blijft op de oude datum staan')
    # de gesloten zaken staan als archief in de gids, maar je kunt er niet meer
    # binnen: de beschrijving telt alleen wat open is, zoals de lijst
    t = re.sub(r'(<meta name="description" content="[^"]*?)\b\d+ zaken',
               rf'\g<1>{open_zaken} zaken', t)
    open(p, 'w', encoding='utf-8').write(t)

# ---- verslag -----------------------------------------------------------------
met_coord = sum(1 for d in data if 'lat' in d)
print(f'{len(data)} zaken, '
      f'{sum(1 for d in data if d["s"] == "Geverifieerd")} geverifieerd, '
      f'{sum(1 for d in data if d["s"] == "Te checken")} te checken, '
      f'{sum(1 for d in data if d["s"] == "Gesloten")} gesloten, '
      f'{sum(1 for d in data if not d.get("t"))} zonder soort')
print(f'{met_coord} met coordinaat, {len(data) - met_coord} zonder')
print(f'soorten: ' + ', '.join(f'{s or "leeg"} {sum(1 for d in data if d.get("t", "") == s)}'
      for s in sorted({d.get('t', '') for d in data})))
print(f"foto's: {sum(len(v) for v in koppeling.values())} gekoppeld aan {len(koppeling)} zaken, "
      f"samen {fotobytes/1024:.0f} KB")
for naam, kand in twijfel:
    print(f'  LET OP: {naam} ' + ('past op meerdere zaken: '
          + '; '.join(f'{r["Naam"]} ({r["Gemeente"]})' for r in kand)
          if kand else 'hoort bij geen enkele zaak'))
for m in stuk:
    print('  LET OP:', m)
print(f'klaar om te publiceren: {sum(len(f) for _, _, f in os.walk(SITE))} bestanden')
