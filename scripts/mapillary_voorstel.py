"""Proef: stelt per café gevelfoto's uit Mapillary voor, om na te kijken.

    python scripts/mapillary_voorstel.py Leuven

Leest de cafés van de live site (of van --data), zoekt per café de straatbeelden
rond zijn coördinaten en schrijft één pagina om door te bladeren:
mapillary-<gemeente>.html, met ernaast dezelfde gegevens als json.

Het script downloadt geen foto's en zet niets op de site. Het toont alleen wat er
bestaat, zodat je kan oordelen of deze bron de moeite loont. De beelden op Mapillary
zijn CC BY-SA 4.0: wie er een overneemt, vermeldt de maker en de licentie.

Toegangssleutel
---------------
Mapillary vraagt een sleutel (gratis): mapillary.com/dashboard/developers, een
toepassing registreren, en het "Client Token" kopiëren. Zet hem in de omgeving,
niet in een bestand in de repo:

    PowerShell:  $env:MAPILLARY_TOKEN = "MLY|..."
    bash:        export MAPILLARY_TOKEN='MLY|...'

Hoe een beeld gekozen wordt
---------------------------
Een beeld telt mee als het dicht genoeg bij het café genomen is (--straal, standaard
45 m), recent genoeg is (--jaren, standaard 4) en de camera naar het café kijkt: de
hoek tussen de kijkrichting en de richting van het café is hoogstens --hoek graden
(standaard 50). Bij een 360-beeld speelt de kijkrichting niet. Per café blijven de
beste --aantal (standaard 4) over, hoogstens twee uit dezelfde opnamerit.
De coördinaat van een café ligt meestal op het pand en niet op de deur, en een
kompas zit er soms naast: elk voorstel moet dus door een mens bekeken worden.
"""
import argparse
import datetime
import html
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = 'https://graph.mapillary.com/images'
VELDEN = ('id', 'captured_at', 'compass_angle', 'computed_compass_angle', 'geometry',
          'computed_geometry', 'is_pano', 'sequence', 'thumb_1024_url', 'creator')
LIVE = 'https://kroegenkaraf.be/data/zaken.json'
ORIGIN = 'https://kroegenkaraf.be'


def sleutel(t):
    t = unicodedata.normalize('NFKD', t or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', t).strip()


def in_gemeente(g, gemeente):
    """'Leuven' past op 'Leuven' en op 'Kessel-Lo (Leuven)', niet op 'Oud-Heverlee'."""
    delen = [sleutel(d) for d in re.split(r'[()]', g or '') if d.strip()]
    return sleutel(gemeente) in delen


def meters(lat1, lon1, lat2, lon2):
    r = 6371000
    a, b = math.radians(lat1), math.radians(lat2)
    h = (math.sin((b - a) / 2) ** 2
         + math.cos(a) * math.cos(b) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * r * math.asin(math.sqrt(h))


def richting(lat1, lon1, lat2, lon2):
    """Kompasrichting in graden van punt 1 naar punt 2 (0 = noord, 90 = oost)."""
    a, b = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(b)
    x = math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(dl)
    return math.degrees(math.atan2(y, x)) % 360


def hoekverschil(a, b):
    return abs((a - b + 180) % 360 - 180)


def vak(lat, lon, straal):
    """Een vierkant van 2 x straal meter rond het punt, als west,zuid,oost,noord."""
    dlat = straal / 111320
    dlon = straal / (111320 * math.cos(math.radians(lat)))
    return f'{lon - dlon:.6f},{lat - dlat:.6f},{lon + dlon:.6f},{lat + dlat:.6f}'


def beoordeel(beeld, lat, lon, nu_ms, opties):
    """Geeft een voorstel met een score terug, of None als het beeld niet in aanmerking komt."""
    punt = (beeld.get('computed_geometry') or beeld.get('geometry') or {}).get('coordinates')
    if not punt or not beeld.get('captured_at'):
        return None
    blon, blat = punt[0], punt[1]
    afstand = meters(blat, blon, lat, lon)
    if afstand > opties.straal:
        return None
    jaren = (nu_ms - beeld['captured_at']) / (365.25 * 86400 * 1000)
    if jaren > opties.jaren:
        return None
    pano = bool(beeld.get('is_pano'))
    kompas = beeld.get('computed_compass_angle')
    if kompas is None:
        kompas = beeld.get('compass_angle')
    if pano:
        hoek = 0.0
    elif kompas is None:
        return None
    else:
        hoek = hoekverschil(kompas, richting(blat, blon, lat, lon))
        if hoek > opties.hoek:
            return None
    # Vlak voor de gevel zie je alleen een deur, van ver alleen de straat: rond 15 m is best.
    s_afstand = max(0.0, 1 - abs(afstand - 15) / 30)
    s_hoek = 1 - hoek / opties.hoek if not pano else 0.5
    s_recent = max(0.0, 1 - jaren / opties.jaren)
    score = 0.4 * s_hoek + 0.3 * s_afstand + 0.3 * s_recent - (0.15 if pano else 0)
    maker = beeld.get('creator') or {}
    return {
        'id': str(beeld['id']),
        'score': round(score, 3),
        'afstand': round(afstand),
        'hoek': round(hoek),
        'pano': pano,
        'datum': datetime.datetime.fromtimestamp(beeld['captured_at'] / 1000,
                                                 datetime.timezone.utc).strftime('%Y-%m-%d'),
        'maker': maker.get('username') or '',
        'rit': str(beeld.get('sequence') or ''),
        'beeld': beeld.get('thumb_1024_url') or '',
        'link': f'https://www.mapillary.com/app/?pKey={beeld["id"]}&focus=photo',
    }


def kies(beelden, lat, lon, nu_ms, opties):
    voorstellen = [v for v in (beoordeel(b, lat, lon, nu_ms, opties) for b in beelden) if v]
    voorstellen.sort(key=lambda v: v['score'], reverse=True)
    gekozen, per_rit = [], {}
    for v in voorstellen:
        if per_rit.get(v['rit'], 0) >= 2 and v['rit']:
            continue
        per_rit[v['rit']] = per_rit.get(v['rit'], 0) + 1
        gekozen.append(v)
        if len(gekozen) == opties.aantal:
            break
    return gekozen, len(voorstellen)


class ApiFout(Exception):
    pass


def haal(lat, lon, token, opties, velden=VELDEN):
    sinds = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(days=round(opties.jaren * 365.25))).strftime('%Y-%m-%dT%H:%M:%SZ')
    vraag = urllib.parse.urlencode({'fields': ','.join(velden), 'bbox': vak(lat, lon, opties.straal),
                                    'start_captured_at': sinds, 'limit': 500})
    req = urllib.request.Request(f'{API}?{vraag}', headers={'Authorization': f'OAuth {token}'})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.load(r).get('data', [])
    except urllib.error.HTTPError as fout:
        tekst = fout.read().decode('utf-8', 'replace')[:300]
        # Niet elke sleutel mag elk veld opvragen: dan zonder de maker opnieuw.
        if fout.code == 400 and 'creator' in velden and 'creator' in tekst:
            return haal(lat, lon, token, opties, tuple(v for v in velden if v != 'creator'))
        if fout.code in (401, 403):
            raise ApiFout(f'Mapillary weigert de sleutel ({fout.code}). Klopt MAPILLARY_TOKEN?') from None
        raise ApiFout(f'Mapillary antwoordt {fout.code}: {tekst}') from None
    except (urllib.error.URLError, TimeoutError) as fout:
        raise ApiFout(f'Mapillary is niet bereikbaar: {fout}') from None


def laad_zaken(bron):
    if re.match(r'https?://', bron):
        req = urllib.request.Request(bron, headers={'User-Agent': 'kroegenkaraf-mapillary-proef'})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    return json.loads(Path(bron).read_text(encoding='utf-8'))


def selecteer(zaken, gemeente, ook_met_foto=False):
    """Open cafés in de gemeente met coördinaten; standaard alleen wie nog geen foto heeft."""
    uit = []
    for z in zaken:
        if not in_gemeente(z.get('g'), gemeente) or z.get('s') == 'Gesloten':
            continue
        if 'lat' not in z or 'lon' not in z:
            continue
        if z.get('foto') and not ook_met_foto:
            continue
        uit.append(z)
    return sorted(uit, key=lambda z: sleutel(z.get('n')))


def e(t):
    return html.escape(str(t or ''), quote=True)


def pagina(gemeente, resultaten, overgeslagen, opties):
    met = [r for r in resultaten if r['voorstellen']]
    kop = (f'{len(resultaten)} cafés zonder foto onderzocht; voor {len(met)} is er minstens één voorstel '
           f'({round(100 * len(met) / len(resultaten)) if resultaten else 0}%).')
    blokken = []
    for r in resultaten:
        z = r['zaak']
        titel = (f'<a href="{e(ORIGIN)}/{e(z["u"])}/">{e(z["n"])}</a>' if z.get('u') else e(z['n']))
        kaart = f'https://www.openstreetmap.org/?mlat={z["lat"]}&mlon={z["lon"]}#map=19/{z["lat"]}/{z["lon"]}'
        if r['voorstellen']:
            fotos = ''.join(
                '<figure>'
                + (f'<a href="{e(v["link"])}"><img src="{e(v["beeld"])}" alt="" loading="lazy"></a>' if v['beeld']
                   else f'<a class="leeg" href="{e(v["link"])}">Bekijk op Mapillary</a>')
                + f'<figcaption>{e(v["datum"])} · {v["afstand"]} m'
                + (' · 360°' if v['pano'] else f' · {v["hoek"]}° naast de as')
                + f'<br><a href="{e(v["link"])}">Mapillary</a>'
                + (f' · foto: {e(v["maker"])}' if v['maker'] else '')
                + ' · CC BY-SA 4.0</figcaption></figure>'
                for v in r['voorstellen'])
        else:
            fotos = '<p class="niets">Geen bruikbaar beeld in de buurt.</p>'
        blokken.append(
            f'<section><h2>{titel}</h2><p class="adres">{e(z.get("a"))}{", " if z.get("a") else ""}{e(z.get("g"))}'
            f' · <a href="{e(kaart)}">kaart</a> · {r["in_aanmerking"]} beelden in aanmerking</p>'
            f'<div class="rij">{fotos}</div></section>')
    return f'''<!doctype html>
<html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>Mapillary-voorstellen voor {e(gemeente)}</title>
<style>
body{{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:1200px;padding:24px;color:#132738;background:#faf6ef}}
h1{{margin:0 0 8px}} h2{{margin:32px 0 2px;font-size:20px}} .adres{{margin:0 0 10px;color:#555;font-size:14px}}
.rij{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:12px}}
figure{{margin:0;background:#fff;border:1px solid #ddd}} img{{display:block;width:100%;aspect-ratio:4/3;object-fit:cover}}
figcaption{{padding:6px 8px;font-size:13px}} .niets{{color:#a33;margin:0}}
.leeg{{display:grid;place-items:center;aspect-ratio:4/3;background:#eee}}
.uitleg{{background:#fff;border-left:4px solid #c8502c;padding:10px 14px;font-size:14px}}
</style></head><body>
<h1>Mapillary-voorstellen voor {e(gemeente)}</h1>
<p><strong>{e(kop)}</strong></p>
<p class="uitleg">Beelden van hoogstens {opties.jaren:g} jaar oud, binnen {opties.straal} m van het café, met de camera
naar het café gericht. Kijk bij elk voorstel na of het juiste pand erop staat. De miniaturen komen rechtstreeks van
Mapillary en verlopen na enige tijd: draai het script opnieuw als ze niet meer laden. Er is niets gedownload of
gepubliceerd.{f" {overgeslagen} cafés in {e(gemeente)} hebben al een foto of geen coördinaten en staan er niet bij." if overgeslagen else ""}</p>
{''.join(blokken)}
</body></html>
'''


def main(argv=None):
    p = argparse.ArgumentParser(description='Stelt per café gevelfoto\'s uit Mapillary voor.')
    p.add_argument('gemeente')
    p.add_argument('--data', default=LIVE, help='zaken.json: een url of een bestand (standaard de live site)')
    p.add_argument('--uit', default='.', help='map voor het resultaat')
    p.add_argument('--straal', type=int, default=45)
    p.add_argument('--jaren', type=float, default=4)
    p.add_argument('--hoek', type=int, default=50)
    p.add_argument('--aantal', type=int, default=4)
    p.add_argument('--ook-met-foto', action='store_true', help='ook cafés die al een foto hebben')
    opties = p.parse_args(argv)

    token = os.environ.get('MAPILLARY_TOKEN', '').strip()
    if not token:
        sys.exit('STOP: zet eerst MAPILLARY_TOKEN in de omgeving (zie de uitleg bovenaan dit script).')
    zaken = laad_zaken(opties.data)
    alle = [z for z in zaken if in_gemeente(z.get('g'), opties.gemeente) and z.get('s') != 'Gesloten']
    keuze = selecteer(zaken, opties.gemeente, opties.ook_met_foto)
    if not keuze:
        sys.exit(f'STOP: geen open cafés zonder foto gevonden in {opties.gemeente}.')
    print(f'{opties.gemeente}: {len(alle)} open cafés, {len(keuze)} te onderzoeken')

    nu_ms = time.time() * 1000
    resultaten = []
    for i, z in enumerate(keuze, 1):
        try:
            beelden = haal(z['lat'], z['lon'], token, opties)
        except ApiFout as fout:
            sys.exit(f'STOP bij {z["n"]}: {fout}')
        voorstellen, n = kies(beelden, z['lat'], z['lon'], nu_ms, opties)
        resultaten.append({'zaak': z, 'voorstellen': voorstellen, 'in_aanmerking': n, 'beelden': len(beelden)})
        print(f'  {i:3d}/{len(keuze)} {z["n"]}: {len(beelden)} beelden, {n} in aanmerking')
        time.sleep(0.25)

    uit = Path(opties.uit)
    uit.mkdir(parents=True, exist_ok=True)
    naam = 'mapillary-' + sleutel(opties.gemeente).replace(' ', '-')
    (uit / f'{naam}.html').write_text(pagina(opties.gemeente, resultaten, len(alle) - len(keuze), opties),
                                      encoding='utf-8')
    (uit / f'{naam}.json').write_text(json.dumps(
        [{'naam': r['zaak']['n'], 'url': r['zaak'].get('u', ''), 'gemeente': r['zaak'].get('g', ''),
          'in_aanmerking': r['in_aanmerking'], 'voorstellen': r['voorstellen']} for r in resultaten],
        ensure_ascii=False, indent=1), encoding='utf-8')
    met = sum(bool(r['voorstellen']) for r in resultaten)
    print(f'Klaar: voor {met} van de {len(resultaten)} cafés is er minstens één voorstel.')
    print(f'Open {uit / (naam + ".html")} in je browser.')


if __name__ == '__main__':
    main()
