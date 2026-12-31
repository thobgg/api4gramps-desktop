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
"""Bookmarks of people and the export of the tree.

Run: GRAMPSHOME=<folder with a tree> MA_BAUM=<name> python3 -m unittest tests/test_merken_export.py
With MA_WEB_URL, MA_WEB_USER and MA_WEB_PASSFILE the same requests also go to a Gramps Web server and the answers are
compared (each side with a person of its own tree). The test removes the bookmark it sets on the server.
"""
import gzip
import json
import os
import sys
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_vorschlaege import Grundlage  # noqa: E402
import webapi  # noqa: E402
from webapi import Fehler  # noqa: E402

URL = os.environ.get("MA_WEB_URL", "").rstrip("/")


class Lokal(Grundlage):
    def frage(self, methode, pfad):
        """-> (status, answer); an error of the service as its status and message."""
        try:
            status, antwort, _ = self.dienst.bearbeite(methode, pfad, {"Authorization": f"Bearer {self.token}"}, b"")
            return status, antwort
        except Fehler as e:
            return e.status, e.text

    def export(self, fmt):
        status, antwort = self.frage("POST", f"/api/exporters/{fmt}/file")
        self.assertEqual(status, 202)
        status, aufgabe = self.frage("GET", antwort["task"]["href"])
        self.assertEqual((status, aufgabe["state"], aufgabe["status"]), (200, "SUCCESS", "succeeded"))
        ergebnis = json.loads(aufgabe["result"])
        self.assertEqual(ergebnis, aufgabe["result_object"])
        status, datei, kopf = self.dienst.bearbeite("GET", ergebnis["url"], {"Authorization": f"Bearer {self.token}"}, b"")
        self.assertEqual(status, 200)
        return ergebnis, datei, kopf["Content-Type"]


class MerkenTest(Lokal):
    def test_merken_und_loesen(self):
        h = self.person.handle
        self.assertEqual(self.frage("GET", "/api/bookmarks/people"), (200, []))
        gemeldet = []
        self.dienst.nach_lesezeichen = lambda: gemeldet.append(1)
        self.assertEqual(self.frage("PUT", f"/api/bookmarks/people/{h}"), (200, b""))
        self.assertEqual(self.frage("PUT", f"/api/bookmarks/people/{h}"), (200, b""))  # twice: still once in the list
        self.assertEqual(self.frage("GET", "/api/bookmarks/people"), (200, [h]))
        self.assertEqual(self.db.get_bookmarks().get(), [h])
        self.assertTrue(self.db.db_has_bm_changes())
        self.assertEqual(self.frage("DELETE", f"/api/bookmarks/people/{h}"), (200, b""))
        self.assertEqual(self.frage("DELETE", f"/api/bookmarks/people/{h}"), (404, "Bookmark does not exist"))
        self.assertEqual(self.frage("GET", "/api/bookmarks/people"), (200, []))
        self.assertEqual(len(gemeldet), 2)  # the Gramplet hears of each change, not of the repeated request

    def test_unbekannte_person(self):
        self.assertEqual(self.frage("PUT", "/api/bookmarks/people/0000abcdef"), (404, "Object does not exist"))
        self.assertEqual(self.frage("DELETE", "/api/bookmarks/people/0000abcdef"), (404, "Bookmark does not exist"))
        self.assertEqual(self.db.get_bookmarks().get(), [])
        self.assertFalse(self.db.db_has_bm_changes())

    def test_bleibt_nach_schliessen(self):
        """Gramps saves bookmarks when it closes the tree."""
        from gramps.gen.db.utils import make_database
        h = self.person.handle
        self.frage("PUT", f"/api/bookmarks/people/{h}")
        ordner = self.db.get_save_path()
        self.db.close()
        self.db = make_database("sqlite")
        self.db.load(ordner)
        self.assertEqual(self.db.get_bookmarks().get(), [h])

    def test_ohne_anmeldung(self):
        for methode, pfad in (("PUT", f"/api/bookmarks/people/{self.person.handle}"), ("POST", "/api/exporters/ged/file"),
                              ("GET", "/api/tasks/00ff"), ("GET", "/api/exporters/ged/file/processed/00ff.ged")):
            with self.assertRaises(Fehler) as f:
                self.dienst.bearbeite(methode, pfad, {}, b"")
            self.assertEqual(f.exception.status, 401, pfad)

    def test_merkmale(self):
        features = self.frage("GET", "/api/metadata/")[1]["server"]["features"]
        self.assertIn("bookmarks", features)
        self.assertIn("export", features)


class ExportTest(Lokal):
    def test_gramps_xml(self):
        ergebnis, datei, art = self.export("gramps")
        self.assertEqual(art, "application/x-gramps-xml")
        self.assertRegex(ergebnis["file_name"], r"^[A-Za-z0-9_-]+-\d{4}-\d\d-\d\d\.gramps$")
        text = gzip.decompress(datei).decode("utf-8")
        self.assertIn("<database xmlns=", text)
        self.assertEqual(text.count("<person "), self.db.get_number_of_people())

    def test_gedcom_und_csv(self):
        _, datei, art = self.export("ged")
        self.assertEqual(art, "application/x-gedcom")
        self.assertTrue(datei.startswith(b"0 HEAD"))
        self.assertEqual(datei.count(b" INDI\n"), self.db.get_number_of_people())
        _, datei, art = self.export("csv")
        self.assertTrue(art.startswith("text/x-comma-separated-values"))
        self.assertGreater(datei.count(b"\n"), self.db.get_number_of_people())

    def test_unbekanntes_format(self):
        self.assertEqual(self.frage("POST", "/api/exporters/ged7/file")[0], 404)  # not part of Gramps 6.0
        self.assertEqual(self.frage("POST", "/api/exporters/xyz/file")[0], 404)
        self.assertEqual(self.frage("GET", "/api/tasks/00ff")[0], 404)
        self.assertEqual(self.frage("GET", "/api/exporters/ged/file/processed/00ff.ged")[0], 404)

    def test_eine_datei_und_frist(self):
        erstes, _, _ = self.export("ged")
        zweites, datei, _ = self.export("ged")
        self.assertEqual(self.frage("GET", erstes["url"])[0], 404)  # the next export replaces the file
        self.assertEqual(self.frage("GET", zweites["url"].replace("/ged/", "/csv/"))[0], 404)
        self.assertEqual(self.frage("GET", zweites["url"]), (200, datei))
        alt = webapi.EXPORT_BLEIBT_SEKUNDEN
        webapi.EXPORT_BLEIBT_SEKUNDEN = 0
        try:
            self.assertEqual(self.frage("GET", zweites["url"])[0], 404)
        finally:
            webapi.EXPORT_BLEIBT_SEKUNDEN = alt

    def test_baum_bleibt_wie_er_ist(self):
        vorher = [p.serialize() for p in self.db.iter_people()]
        self.export("gramps")
        self.assertEqual(vorher, [p.serialize() for p in self.db.iter_people()])


class Web:
    def __init__(self):
        with open(os.environ["MA_WEB_PASSFILE"], encoding="utf-8") as f:
            daten = {"username": os.environ.get("MA_WEB_USER", "editor"), "password": f.read().strip()}
        self.token = None
        self.token = json.loads(self.frage("POST", "/api/token/", json.dumps(daten).encode())[1])["access_token"]

    def frage(self, methode, pfad, rumpf=None):
        """-> (status, bytes, type of the content)"""
        kopf = {"Content-Type": "application/json"}
        if self.token:
            kopf["Authorization"] = f"Bearer {self.token}"
        a = urllib.request.Request(URL + pfad, method=methode, headers=kopf, data=rumpf)
        try:
            with urllib.request.urlopen(a, timeout=120) as r:
                return r.status, r.read(), r.headers.get("Content-Type")
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers.get("Content-Type")


@unittest.skipUnless(URL, "MA_WEB_URL nicht gesetzt")
class VergleichTest(Lokal):
    @classmethod
    def setUpClass(cls):
        cls.web = Web()

    def test_lesezeichen(self):
        vorher = json.loads(self.web.frage("GET", "/api/bookmarks/people")[1])
        fremd = next(p["handle"] for p in json.loads(self.web.frage("GET", "/api/people/?pagesize=5&keys=handle")[1])
                     if p["handle"] not in vorher)
        eigen = self.person.handle
        try:
            for methode, ziel in (("PUT", "h"), ("PUT", "h"), ("DELETE", "h"), ("DELETE", "h"), ("PUT", "0000abcdef"),
                                  ("DELETE", "0000abcdef")):
                status, text, _ = self.web.frage(methode, "/api/bookmarks/people/" + (fremd if ziel == "h" else ziel),
                                                 b"" if methode == "PUT" else None)
                wir, antwort = self.frage(methode, "/api/bookmarks/people/" + (eigen if ziel == "h" else ziel))
                self.assertEqual(wir, status, (methode, ziel))
                if status == 200:
                    self.assertEqual((antwort, text), (b"", b""))
                else:
                    self.assertEqual(antwort, json.loads(text)["error"]["message"])
        finally:
            self.web.frage("DELETE", "/api/bookmarks/people/" + fremd)
        self.assertEqual(json.loads(self.web.frage("GET", "/api/bookmarks/people")[1]), vorher)

    def test_export(self):
        for fmt in ("gramps", "ged", "csv"):
            status, text, _ = self.web.frage("POST", f"/api/exporters/{fmt}/file", b"")
            self.assertEqual(status, 202)
            for _ in range(120):
                aufgabe = json.loads(self.web.frage("GET", json.loads(text)["task"]["href"])[1])
                if aufgabe["state"] in ("SUCCESS", "FAILURE"):
                    break
                time.sleep(1)
            status, antwort = self.frage("POST", f"/api/exporters/{fmt}/file")
            self.assertEqual(status, 202)
            unsere = self.frage("GET", antwort["task"]["href"])[1]
            self.assertEqual(set(antwort["task"]), {"href", "id"})
            for feld in ("state", "status"):
                self.assertEqual(unsere[feld], aufgabe[feld])
            dort, hier = json.loads(aufgabe["result"]), json.loads(unsere["result"])
            self.assertEqual(set(hier), set(dort))
            self.assertEqual(hier["file_type"], dort["file_type"])
            _, datei, art = self.web.frage("GET", dort["url"])
            _, unsere_datei, unsere_art = self.export(fmt)
            self.assertEqual(unsere_art, art)
            self.assertEqual(unsere_datei[:2] == b"\x1f\x8b", datei[:2] == b"\x1f\x8b")
        self.assertEqual(self.web.frage("POST", "/api/exporters/xyz/file", b"")[0],
                         self.frage("POST", "/api/exporters/xyz/file")[0])


if __name__ == "__main__":
    unittest.main()
