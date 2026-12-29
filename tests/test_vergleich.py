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
Comparison with a real Gramps Web server: the same requests (in the form gwAnd sends them) go to Gramps Web and to
Mobile Access, where every proposal is accepted. Afterwards the records must be the same on both sides.

Run: GRAMPSHOME=<folder with test tree> MA_WEB_URL=http://host:port MA_WEB_USER=<editor account> \
     MA_WEB_PASSFILE=<file with the password> python3 -m unittest tests/test_vergleich.py
Without MA_WEB_URL the test is skipped. On the server it only touches records it created itself and deletes them
again at the end, also after a failure.
"""
import json
import os
import secrets
import sys
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_familien import familie, kindverweis, person  # noqa: E402
from test_vorschlaege import Grundlage  # noqa: E402

URL = os.environ.get("MA_WEB_URL", "").rstrip("/")
OHNE = {"change", "gramps_id"}  # Zeitstempel und Nummer vergibt jede Seite selbst


def gleichbar(x):
    if isinstance(x, dict):
        # Ein gelöster Elternteil: Gramps Web speichert "" (gwAnd schickt null), Gramps Desktop selbst und Mobile Access
        # speichern None wie bei einer Familie, die nie einen hatte. Beides heißt „kein Elternteil“.
        return {k: (gleichbar(v) or None) if k in ("father_handle", "mother_handle") else gleichbar(v)
                for k, v in x.items() if k not in OHNE and k != "_class"}
    if isinstance(x, list):
        return [gleichbar(v) for v in x]
    return x


class Web:
    def __init__(self):
        with open(os.environ["MA_WEB_PASSFILE"], encoding="utf-8") as f:
            daten = {"username": os.environ.get("MA_WEB_USER", "editor"), "password": f.read().strip()}
        self.token = None
        self.token = self.anfrage("POST", "/api/token/", daten)[1]["access_token"]

    def anfrage(self, methode, pfad, rumpf=None):
        kopf = {"Content-Type": "application/json"}
        if self.token:
            kopf["Authorization"] = f"Bearer {self.token}"
        a = urllib.request.Request(URL + pfad, method=methode, headers=kopf,
                                   data=json.dumps(rumpf).encode() if rumpf is not None else None)
        try:
            with urllib.request.urlopen(a, timeout=30) as r:
                text = r.read()
                return r.status, (json.loads(text) if text else None)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace")[:300]


@unittest.skipUnless(URL, "MA_WEB_URL nicht gesetzt")
class VergleichTest(Grundlage):
    maxDiff = None

    def setUp(self):
        super().setUp()
        self.web = Web()
        self.h = {n: secrets.token_hex(13) for n in ("a", "b", "c", "d", "f", "geburt", "heirat")}
        self.angelegt = []  # (art, handle) auf dem Server, zum Aufräumen

    def tearDown(self):
        for art, handle in reversed(self.angelegt):
            self.web.anfrage("DELETE", f"/api/{art}/{handle}")
        super().tearDown()

    def beide(self, methode, pfad, rumpf=None, erwartet=(200, 201)):
        """Dieselbe Anfrage an beide; bei Mobile Access danach alle Vorschläge übernehmen."""
        w = self.web.anfrage(methode, pfad, rumpf)
        m = self.anfrage(methode, pfad, rumpf)
        self.assertIn(w[0], erwartet, (pfad, w))
        self.assertIn(m[0], erwartet, (pfad, m))
        if methode == "POST":
            arten = {"Person": "people", "Event": "events", "Family": "families"}
            self.angelegt += [(arten[o["_class"]], o["handle"]) for o in rumpf]
        return w, m

    def uebernehmen(self):
        for v in list(self.v.liste):
            self.v.uebernehmen(self.db, v["id"])

    def familie_aendern(self, aendern):
        """Wie gwAnd: jede Seite liefert ihre Familie frisch, dieselbe Änderung, zurück an dieselbe Seite."""
        pfad = f"/api/families/{self.h['f']}"
        _, w = self.web.anfrage("GET", pfad)
        _, m, _ = self.anfrage("GET", pfad)
        aendern(w)
        aendern(m)
        self.assertEqual(self.web.anfrage("PUT", pfad, w)[0], 200)
        self.assertEqual(self.anfrage("PUT", pfad, m)[0], 200)
        self.uebernehmen()

    def vergleichen(self, schritt):
        arten = [("people", n) for n in "abcd"] + [("families", "f"), ("events", "geburt"), ("events", "heirat")]
        for art, n in arten:
            if (art, self.h[n]) not in self.angelegt:
                continue
            pfad = f"/api/{art}/{self.h[n]}"
            sw, w = self.web.anfrage("GET", pfad)
            sm, m, _ = self.anfrage("GET", pfad)
            self.assertEqual((sw, sm), (200, 200), (schritt, pfad))
            self.assertEqual(gleichbar(m), gleichbar(w), f"{schritt}: {art} {n}")

    def test_gleiche_anfragen_gleiche_datensaetze(self):
        h = self.h
        # 1. Neue Person mit Geburt
        a = person(h["a"], "Vergleich", "Mobileaccess")
        a["event_ref_list"] = [{"_class": "EventRef", "ref": h["geburt"], "role": "Primary"}]
        a["birth_ref_index"] = 0
        self.beide("POST", "/api/objects/", [self.neues_ereignis(h["geburt"], typ="Birth", jahr=1901), a])
        self.uebernehmen()
        self.vergleichen("neue Person mit Geburt")
        # 2. Partner: neue Person und neue Familie in einem Schritt
        self.beide("POST", "/api/objects/", [person(h["b"], "Partnerin", "Mobileaccess", 0),
                                             familie(h["f"], vater=h["a"], mutter=h["b"])])
        self.uebernehmen()
        self.vergleichen("Partner")
        # 3. und 4. Kinder in zwei Schritten: neue Person, dann die Familie ändern
        for n in ("c", "d"):
            time.sleep(1.1)  # der Server führt change sekundengenau
            self.beide("POST", "/api/objects/", [person(h[n], f"Kind {n}", "Mobileaccess")])
            self.familie_aendern(lambda f, n=n: f["child_ref_list"].append(kindverweis(h[n])))
            self.vergleichen(f"Kind {n}")
        # 5. Kinder umordnen
        time.sleep(1.1)
        self.familie_aendern(lambda f: f["child_ref_list"].reverse())
        self.vergleichen("Kinder umgeordnet")
        # 6. Kind lösen
        time.sleep(1.1)
        self.familie_aendern(lambda f: f.__setitem__("child_ref_list", [c for c in f["child_ref_list"] if c["ref"] != h["c"]]))
        self.vergleichen("Kind gelöst")
        # 7. Elternteil lösen
        time.sleep(1.1)
        self.familie_aendern(lambda f: f.__setitem__("mother_handle", None))
        self.vergleichen("Mutter gelöst")
        # 8. Familienereignis
        time.sleep(1.1)
        self.beide("POST", "/api/objects/", [self.neues_ereignis(h["heirat"], typ="Marriage", jahr=1925)])
        self.familie_aendern(lambda f: f["event_ref_list"].append({"_class": "EventRef", "ref": h["heirat"], "role": "Family"}))
        self.vergleichen("Familienereignis")


if __name__ == "__main__":
    unittest.main()
