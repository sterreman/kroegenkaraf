"""Kleine controles op wat de bouw naast de pagina's schrijft: llms.txt, feed.xml
en de gestructureerde data in de startpagina. Draait zonder csv en zonder netwerk."""
import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import artikels as A
import cafepaginas as C

REPO = Path(__file__).resolve().parents[1]


class FeedTest(unittest.TestCase):
    def setUp(self):
        self.artikels = A.ordenen(A.laad(REPO))
        self.feed = ET.fromstring(C.feed_tekst(self.artikels))

    def test_elk_artikel_met_datum_staat_erin(self):
        met_datum = [a for a in self.artikels if C.iso_dag(a.get('datum'))]
        links = [i.findtext('link') for i in self.feed.iter('item')]
        self.assertEqual(links, [C.ORIGIN + a['url'] for a in met_datum])

    def test_elk_item_is_volledig(self):
        for item in self.feed.iter('item'):
            for veld in ('title', 'link', 'guid', 'pubDate'):
                self.assertTrue(item.findtext(veld), veld)

    def test_tekens_worden_ontsnapt(self):
        feed = ET.fromstring(C.feed_tekst([{'titel': 'Pint & <praat>.', 'url': '/x', 'datum': '2026-01-02',
                                            'omschrijving': '"Santé" & co'}]))
        item = feed.find('channel/item')
        self.assertEqual(item.findtext('title'), 'Pint & <praat>')
        self.assertEqual(item.findtext('description'), '"Santé" & co')
        self.assertEqual(item.findtext('pubDate'), 'Fri, 02 Jan 2026 00:00:00 +0000')

    def test_zonder_datum_blijft_weg(self):
        feed = ET.fromstring(C.feed_tekst([{'titel': 'Zonder', 'url': '/z'}]))
        self.assertEqual(len(list(feed.iter('item'))), 0)


class LlmsTest(unittest.TestCase):
    def test_telt_alleen_open_zaken(self):
        data = [{'n': 'A', 's': 'Geverifieerd'}, {'n': 'B', 's': 'Gesloten'}, {'n': 'C'}]
        tekst = C.llms_tekst(data, {'x': {}}, {'Antwerpen': {'u': 'provincie/antwerpen', 'naam': 'Antwerpen'}},
                             [{'titel': 'Bij de kachel.', 'url': '/bij-de-kachel'}])
        self.assertIn(': 2 zaken in 1 gemeenten', tekst)
        self.assertIn(f'({C.ORIGIN}/provincie/antwerpen/)', tekst)
        self.assertIn(f'[Bij de kachel]({C.ORIGIN}/bij-de-kachel)', tekst)
        self.assertIn(f'({C.ORIGIN}/feed.xml)', tekst)


class StartpaginaTest(unittest.TestCase):
    def test_gestructureerde_data_is_geldige_json(self):
        t = (REPO / 'index.html').read_text(encoding='utf-8')
        blokken = re.findall(r'<script type="application/ld\+json">(.*?)</script>', t, re.S)
        self.assertEqual(len(blokken), 1)
        soorten = {x['@type'] for x in json.loads(blokken[0])['@graph']}
        self.assertEqual(soorten, {'Organization', 'WebSite'})

    def test_feed_staat_in_de_kop(self):
        for pagina in ('index.html', 'oppad.html'):
            t = (REPO / pagina).read_text(encoding='utf-8')
            self.assertIn('type="application/rss+xml"', t, pagina)


if __name__ == '__main__':
    unittest.main()
