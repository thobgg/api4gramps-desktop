#
# Mobile Access - shares the family tree open in Gramps Desktop with the Android app gwAnd
#
# Copyright (C) 2026  Thomas Bugge
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.
#
"""
Tests for paired phones (sign-in kept across restarts of Gramps). Needs no family tree.

Run: python3 -m unittest tests/test_kopplungen.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "MobileAccess"))

import kopplungen as kmod  # noqa: E402
from kopplungen import Kopplungen  # noqa: E402
from webapi import MAX_RUMPF, Dienst, Fehler, rumpf_lesen  # noqa: E402

GWAND = "gwAnd/1.5.1 (Android 16)"


class Uhr:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


class KopplungenTest(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.uhr = Uhr()
        self.dienst = self.neuer_dienst()

    def tearDown(self):
        shutil.rmtree(self.ordner)

    def neuer_dienst(self):
        """Like a restart of Gramps: new objects, same folder."""
        return Dienst(None, "code", "Baum", None, Kopplungen(self.ordner, jetzt=self.uhr))

    def anfrage(self, methode, pfad, token=None, rumpf=None, dienst=None, kennung=None):
        kopf = {"User-Agent": GWAND}
        if kennung:
            kopf["x-device-id"] = kennung
        if token:
            kopf["Authorization"] = f"Bearer {token}"
        try:
            return (dienst or self.dienst).bearbeite(methode, pfad, kopf, json.dumps(rumpf).encode() if rumpf else b"")[:2]
        except Fehler as e:
            return e.status, {}

    def koppeln(self, dienst=None, kennung=None):
        status, a = self.anfrage("POST", "/api/token/", rumpf={"password": "code"}, dienst=dienst, kennung=kennung)
        self.assertEqual(status, 200)
        return a["access_token"], a["refresh_token"]

    def test_falscher_code(self):
        self.assertEqual(self.anfrage("POST", "/api/token/", rumpf={"password": "x"})[0], 403)

    def test_zugang_und_erneuern(self):
        zugang, refresh = self.koppeln()
        self.assertNotEqual(zugang, refresh)
        self.assertEqual(self.anfrage("GET", "/api/users/-/", zugang)[0], 200)
        self.assertEqual(self.anfrage("GET", "/api/users/-/", refresh)[0], 401)  # refresh is no access token
        status, a = self.anfrage("POST", "/api/token/refresh/", refresh)
        self.assertEqual(status, 200)
        self.assertEqual(self.anfrage("GET", "/api/users/-/", a["access_token"])[0], 200)

    def test_zugang_laeuft_nach_15_minuten_ab(self):
        zugang, refresh = self.koppeln()
        self.uhr.t += kmod.ZUGANG_SEKUNDEN + 1
        self.assertEqual(self.anfrage("GET", "/api/users/-/", zugang)[0], 401)
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", refresh)[0], 200)

    def test_bleibt_nach_neustart_gekoppelt(self):
        zugang, refresh = self.koppeln()
        neu = self.neuer_dienst()
        self.assertEqual(self.anfrage("GET", "/api/users/-/", zugang, dienst=neu)[0], 401)
        status, a = self.anfrage("POST", "/api/token/refresh/", refresh, dienst=neu)
        self.assertEqual(status, 200)
        self.assertEqual(self.anfrage("GET", "/api/users/-/", a["access_token"], dienst=neu)[0], 200)

    def test_kein_token_im_klartext(self):
        zugang, refresh = self.koppeln()
        inhalt = open(os.path.join(self.ordner, "kopplungen.json"), encoding="utf-8").read()
        self.assertNotIn(refresh, inhalt)
        self.assertNotIn(zugang, inhalt)
        self.assertIn(GWAND, inhalt)

    def test_trennen_sperrt_sofort(self):
        zugang, refresh = self.koppeln()
        k = self.dienst.kopplungen
        k.trennen(k.alle[0]["id"])
        self.assertEqual(self.anfrage("GET", "/api/users/-/", zugang)[0], 401)
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", refresh)[0], 401)
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", refresh, dienst=self.neuer_dienst())[0], 401)

    def test_trennen_betrifft_nur_ein_handy(self):
        _, r1 = self.koppeln()
        _, r2 = self.koppeln()
        k = self.dienst.kopplungen
        k.trennen(k.alle[0]["id"])
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", r1)[0], 401)
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", r2)[0], 200)
        k.alle_trennen()
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", r2)[0], 401)

    def test_verfaellt_nach_90_tagen_ohne_benutzung(self):
        _, refresh = self.koppeln()
        self.uhr.t += kmod.UNBENUTZT_SEKUNDEN - 3600
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", refresh)[0], 200)  # used: counts again
        self.uhr.t += kmod.UNBENUTZT_SEKUNDEN - 3600
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", refresh)[0], 200)
        self.uhr.t += kmod.UNBENUTZT_SEKUNDEN + 1
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", refresh)[0], 401)
        self.assertEqual(self.dienst.kopplungen.alle, [])

    def test_unbekanntes_token(self):
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", "falsch")[0], 401)
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/")[0], 401)
        self.assertEqual(self.anfrage("GET", "/api/users/-/")[0], 401)

    def test_dasselbe_handy_ersetzt_seinen_eintrag(self):
        a, b = "3f2b8c1e-7a44-4d0e-9a51-0c6f2d9e1b77", "9d1c7e52-0b3a-4f6e-8c2d-5a4b3c2d1e0f"
        zugang1, refresh1 = self.koppeln(kennung=a)
        zugang_b, _ = self.koppeln(kennung=b)
        zugang2, refresh2 = self.koppeln(kennung=a)
        self.assertEqual(len(self.dienst.kopplungen.alle), 2)
        self.assertEqual(self.anfrage("GET", "/api/users/-/", zugang1)[0], 401)   # der alte Zugang dieses Handys ist weg
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", refresh1)[0], 401)
        self.assertEqual(self.anfrage("GET", "/api/users/-/", zugang2)[0], 200)
        self.assertEqual(self.anfrage("POST", "/api/token/refresh/", refresh2)[0], 200)
        self.assertEqual(self.anfrage("GET", "/api/users/-/", zugang_b)[0], 200)  # das andere Handy bleibt
        neu = self.neuer_dienst()  # auch nach einem Neustart von Gramps
        self.koppeln(dienst=neu, kennung=a)
        self.assertEqual(len(neu.kopplungen.alle), 2)

    def test_ohne_oder_mit_unbrauchbarer_kennung_wie_bisher(self):
        self.koppeln()
        self.koppeln()
        for unbrauchbar in ("kurz", "x" * 65, "mit leerzeichen 12345", "../../etc/passwd"):
            self.koppeln(kennung=unbrauchbar)
            self.koppeln(kennung=unbrauchbar)
        self.assertEqual(len(self.dienst.kopplungen.alle), 10)
        self.assertFalse(any("kennung" in k for k in self.dienst.kopplungen.alle))

    def test_ohne_anmeldung_kein_name_des_baums(self):
        """Like Gramps Web: /api/metadata/ names the tree and its size, so it needs a sign-in."""
        self.assertEqual(self.anfrage("GET", "/api/metadata/")[0], 401)
        self.assertEqual(self.anfrage("GET", "/api/metadata/", "falsch")[0], 401)


class RumpfTest(unittest.TestCase):
    def lesen(self, laenge, inhalt=b""):
        return rumpf_lesen({} if laenge is None else {"Content-Length": laenge}, io.BytesIO(inhalt))

    def test_liest_genau_die_angegebene_laenge(self):
        self.assertEqual(self.lesen("5", b"hallo welt"), b"hallo")
        self.assertEqual(self.lesen(None, b"x"), b"")
        self.assertEqual(self.lesen("0", b"x"), b"")
        self.assertEqual(len(self.lesen(str(MAX_RUMPF), b"x" * MAX_RUMPF)), MAX_RUMPF)

    def test_zu_gross_wird_nicht_gelesen(self):
        strom = io.BytesIO(b"x" * 10)
        with self.assertRaises(Fehler) as f:
            rumpf_lesen({"Content-Length": str(MAX_RUMPF + 1)}, strom)
        self.assertEqual(f.exception.status, 413)
        self.assertEqual(strom.tell(), 0)

    def test_unbrauchbare_laenge(self):
        for wert in ("abc", "-1", "1.5", "0x10"):
            with self.assertRaises(Fehler) as f:
                self.lesen(wert)
            self.assertEqual(f.exception.status, 400, wert)


if __name__ == "__main__":
    unittest.main()
