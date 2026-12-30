"""De keuze van Mapillary-beelden, zonder netwerk en zonder sleutel."""
import argparse
import unittest

import mapillary_voorstel as M

OPTIES = argparse.Namespace(straal=45, jaren=4, hoek=50, aantal=4)
DAG = 86400 * 1000
NU = 1_800_000_000_000
CAFE = (50.8790, 4.7010)


def beeld(id_, dlat, dlon, kompas, dagen=30, pano=False, rit='r1'):
    return {'id': id_, 'captured_at': NU - dagen * DAG, 'computed_compass_angle': kompas, 'is_pano': pano,
            'sequence': rit, 'computed_geometry': {'type': 'Point', 'coordinates': [CAFE[1] + dlon, CAFE[0] + dlat]},
            'thumb_1024_url': f'https://voorbeeld.test/{id_}.jpg', 'creator': {'username': 'fotograaf'}}


class GemeenteTest(unittest.TestCase):
    def test_hoofd_en_deelgemeente(self):
        self.assertTrue(M.in_gemeente('Leuven', 'leuven'))
        self.assertTrue(M.in_gemeente('Kessel-Lo (Leuven)', 'Leuven'))
        self.assertFalse(M.in_gemeente('Oud-Heverlee', 'Heverlee'))
        self.assertFalse(M.in_gemeente('', 'Leuven'))

    def test_selectie(self):
        zaken = [{'n': 'B', 'g': 'Leuven', 'lat': 1, 'lon': 1},
                 {'n': 'A', 'g': 'Leuven', 'lat': 1, 'lon': 1, 'foto': 'x'},
                 {'n': 'C', 'g': 'Leuven', 'lat': 1, 'lon': 1, 's': 'Gesloten'},
                 {'n': 'D', 'g': 'Leuven'}, {'n': 'E', 'g': 'Gent', 'lat': 1, 'lon': 1}]
        self.assertEqual([z['n'] for z in M.selecteer(zaken, 'Leuven')], ['B'])
        self.assertEqual([z['n'] for z in M.selecteer(zaken, 'Leuven', ook_met_foto=True)], ['A', 'B'])


class MeetkundeTest(unittest.TestCase):
    def test_richting_en_afstand(self):
        self.assertAlmostEqual(M.richting(50, 4, 51, 4), 0, places=3)
        self.assertAlmostEqual(M.richting(50, 4, 50, 5), 90, delta=1)
        self.assertEqual(M.hoekverschil(350, 10), 20)
        self.assertAlmostEqual(M.meters(50, 4, 50.001, 4), 111.2, delta=0.5)


class KeuzeTest(unittest.TestCase):
    def kies(self, beelden):
        return M.kies(beelden, CAFE[0], CAFE[1], NU, OPTIES)[0]

    def test_camera_moet_naar_het_cafe_kijken(self):
        # 15 m ten zuiden van het café: naar het noorden kijken is goed, naar het zuiden niet
        zuid = -15 / 111320
        self.assertEqual([v['id'] for v in self.kies([beeld('goed', zuid, 0, 0), beeld('weg', zuid, 0, 180)])], ['goed'])

    def test_te_ver_en_te_oud_vallen_af(self):
        zuid = -15 / 111320
        self.assertEqual(self.kies([beeld('ver', -90 / 111320, 0, 0), beeld('oud', zuid, 0, 0, dagen=5 * 366)]), [])

    def test_recent_wint_van_oud_en_hoogstens_twee_per_rit(self):
        zuid = -15 / 111320
        ids = [v['id'] for v in self.kies([beeld('oud', zuid, 0, 0, dagen=1200), beeld('nieuw', zuid, 0, 0, dagen=10),
                                           beeld('derde', zuid, 0, 5, dagen=20), beeld('ander', zuid, 0, 0, 40, rit='r2')])]
        self.assertEqual(ids[0], 'nieuw')
        self.assertEqual(sum(i in ('oud', 'nieuw', 'derde') for i in ids), 2)
        self.assertIn('ander', ids)

    def test_pano_telt_mee_ongeacht_de_richting(self):
        v = self.kies([beeld('rond', -15 / 111320, 0, 180, pano=True)])
        self.assertEqual(len(v), 1)
        self.assertTrue(v[0]['pano'])


class PaginaTest(unittest.TestCase):
    def test_pagina_noemt_maker_en_licentie(self):
        z = {'n': 'Café <Test>', 'g': 'Leuven', 'a': 'Markt 1', 'lat': CAFE[0], 'lon': CAFE[1], 'u': 'cafe/leuven/test'}
        v, n = M.kies([beeld('1', -15 / 111320, 0, 0)], CAFE[0], CAFE[1], NU, OPTIES)
        t = M.pagina('Leuven', [{'zaak': z, 'voorstellen': v, 'in_aanmerking': n},
                                {'zaak': dict(z, n='Leeg'), 'voorstellen': [], 'in_aanmerking': 0}], 3, OPTIES)
        self.assertIn('Café &lt;Test&gt;', t)
        self.assertIn('foto: fotograaf', t)
        self.assertIn('CC BY-SA 4.0', t)
        self.assertIn('voor 1 is er minstens één voorstel (50%)', t)
        self.assertIn('Geen bruikbaar beeld', t)


if __name__ == '__main__':
    unittest.main()
