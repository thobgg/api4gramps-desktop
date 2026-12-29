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
Tests for reading: tree queries with the filter rules of Gramps, name search, extend, media and thumbnails.

Run: GRAMPSHOME=<folder with test tree> MA_BAUM=<tree name> [MA_MEDIEN=<folder with the media files>] \
     python3 -m unittest tests/test_lesen.py
Without MA_MEDIEN the tests for thumbnails and files are skipped. The tree is opened read-only in a copy.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "MobileAccess"))

from gramps.gen.db.utils import make_database  # noqa: E402
from gramps.gen.lib import EventType  # noqa: E402
from gramps.gen.utils.file import media_path_full  # noqa: E402

from kopplungen import Kopplungen  # noqa: E402
from webapi import Dienst, Fehler  # noqa: E402

QUELLE = os.environ["GRAMPSHOME"]
BAUM = os.environ.get("MA_BAUM", "Falkenrath")
MEDIEN = os.environ.get("MA_MEDIEN")


class LesenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        shutil.copytree(os.path.join(QUELLE, "gramps", "grampsdb"), os.path.join(cls.tmp, "grampsdb"))
        ordner = next(os.path.join(cls.tmp, "grampsdb", d) for d in os.listdir(os.path.join(cls.tmp, "grampsdb"))
                      if open(os.path.join(cls.tmp, "grampsdb", d, "name.txt")).read().strip() == BAUM)
        if os.path.exists(os.path.join(ordner, "lock")):
            os.remove(os.path.join(ordner, "lock"))
        cls.db = make_database(open(os.path.join(ordner, "database.txt")).read().strip())
        cls.db.load(ordner)
        if MEDIEN:
            cls.db.set_mediapath(MEDIEN)
        cls.dienst = Dienst(cls.db, "pw", BAUM, None, Kopplungen())
        _, a, _ = cls.dienst.bearbeite("POST", "/api/token/", {}, json.dumps({"password": "pw"}).encode())
        cls.kopf = {"Authorization": f"Bearer {a['access_token']}"}
        # a person with both parents and children
        cls.mitte = next(p for p in cls.db.iter_people()
                         if p.get_main_parents_family_handle() and p.get_family_handle_list()
                         and any(cls.db.get_family_from_handle(f).get_child_ref_list() for f in p.get_family_handle_list()))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        shutil.rmtree(cls.tmp)

    def anfrage(self, pfad, **q):
        from urllib.parse import urlencode
        try:
            return self.dienst.bearbeite("GET", pfad + ("?" + urlencode(q) if q else ""), self.kopf, b"")
        except Fehler as e:
            return e.status, {"message": e.text}, {}

    @staticmethod
    def regel(name, *werte):
        return json.dumps({"rules": [{"name": name, "values": list(werte)}]})

    def handles(self, antwort):
        return {p["handle"] for p in antwort[1]}

    def test_vorfahren_wie_gwand(self):
        fam = self.db.get_family_from_handle(self.mitte.get_main_parents_family_handle())
        eltern = {h for h in (fam.get_father_handle(), fam.get_mother_handle()) if h}
        a = self.anfrage("/api/people/", rules=self.regel("IsLessThanNthGenerationAncestorOf", self.mitte.gramps_id, "2"),
                         profile="self", extend="primary_parent_family", keys="handle,gramps_id,extended")
        self.assertEqual(a[0], 200, a[1])
        self.assertEqual(self.handles(a), {self.mitte.handle} | eltern)
        for p in a[1]:
            self.assertEqual(set(p["extended"]), {"primary_parent_family"})

    def test_nachkommen_wie_gwand(self):
        kinder = {r.ref for f in self.mitte.get_family_handle_list()
                  for r in self.db.get_family_from_handle(f).get_child_ref_list()}
        a = self.anfrage("/api/people/", rules=self.regel("IsLessThanNthGenerationDescendantOf", self.mitte.gramps_id, "1"),
                         extend="family_list", keys="handle,extended")
        self.assertEqual(a[0], 200, a[1])
        self.assertEqual(self.handles(a), kinder)
        self.assertIn("families", a[1][0]["extended"])

    def test_namenssuche(self):
        name = self.mitte.get_primary_name().get_surname()
        a = self.anfrage("/api/people/", rules=self.regel("SearchName", name), sort="name", profile="self")
        self.assertEqual(a[0], 200, a[1])
        erwartet = {p.handle for p in self.db.iter_people()
                    if any(name.lower() in n.get_surname().lower() or name.lower() in n.get_first_name().lower()
                           for n in [p.get_primary_name()] + p.get_alternate_names())}
        self.assertTrue(erwartet <= self.handles(a))
        self.assertIn(self.mitte.handle, self.handles(a))

    def test_nachladen_nach_handle_bleibt(self):
        hs = [p.handle for p in list(self.db.iter_people())[:3]]
        a = self.anfrage("/api/people/", rules=self.regel("MatchesQuery", "handle in [" + ",".join(f'"{h}"' for h in hs) + "]"))
        self.assertEqual([p["handle"] for p in a[1]], hs)

    def test_heiraten_fuer_den_baum(self):
        fam = next(f for f in self.db.iter_families()
                   if any(self.db.get_event_from_handle(r.ref).get_type() == EventType.MARRIAGE for r in f.get_event_ref_list()))
        a = self.anfrage("/api/families/", rules=self.regel("MatchesQuery", f'handle in ["{fam.handle}"]'),
                         profile="self", keys="handle,profile")
        self.assertEqual(a[0], 200, a[1])
        self.assertEqual(set(a[1][0]), {"handle", "profile"})
        self.assertTrue(a[1][0]["profile"]["marriage"]["date"])

    def test_lebenslauf_in_der_sprache_von_gwand(self):
        fam = next(f for f in self.db.iter_families() if f.get_father_handle() and f.get_mother_handle()
                   and self.db.get_person_from_handle(f.get_mother_handle()).get_birth_ref())
        mann = self.db.get_person_from_handle(fam.get_father_handle())
        for sprache, geburt, frau in (("en", "Birth", "Wife"), ("de", "Geburt", "Ehefrau")):
            s, a, _ = self.anfrage(f"/api/people/{mann.handle}/timeline", locale=sprache)
            self.assertEqual(s, 200)
            self.assertIn(f"{geburt} ({frau})", [e["label"] for e in a], sprache)
        s, a, _ = self.anfrage(f"/api/people/{mann.handle}/timeline", locale="en")
        alter = " ".join(e["age"] for e in a)
        self.assertNotRegex(alter, r"Jahre|Monate|Tage", alter)

    def test_unbekannte_regel(self):
        self.assertEqual(self.anfrage("/api/people/", rules=self.regel("GibtEsNicht"))[0], 400)

    def test_medienliste_und_verweise(self):
        a = self.anfrage("/api/media/", page="1", pagesize="10", sort="-change", keys="handle,gramps_id,desc,mime,path,private")
        self.assertEqual(a[0], 200)
        self.assertEqual(int(a[2]["X-Total-Count"]), self.db.get_number_of_media())
        self.assertEqual(len(a[1]), min(10, self.db.get_number_of_media()))
        person = next(p for p in self.db.iter_people() if p.get_media_list())
        h = person.get_media_list()[0].ref
        d = self.anfrage(f"/api/media/{h}", profile="all")
        self.assertEqual(d[0], 200)
        self.assertIn(person.gramps_id, [r["gramps_id"] for r in d[1]["profile"]["references"]["person"]])

    def test_ohne_datei_404(self):
        m = next(self.db.iter_media())
        if os.path.isfile(media_path_full(self.db, m.get_path())):
            self.skipTest("Dateien vorhanden")
        self.assertEqual(self.anfrage(f"/api/media/{m.handle}/thumbnail/200")[0], 404)

    @unittest.skipUnless(MEDIEN, "MA_MEDIEN nicht gesetzt")
    def test_vorschaubild(self):
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib

        def bild(daten):
            lader = GdkPixbuf.PixbufLoader()
            lader.write(daten)
            lader.close()
            return lader.get_pixbuf()
        m = next(m for m in self.db.iter_media() if m.get_mime_type().startswith("image/")
                 and os.path.isfile(media_path_full(self.db, m.get_path())))
        s, daten, kopf = self.anfrage(f"/api/media/{m.handle}/thumbnail/200")
        self.assertEqual((s, kopf["Content-Type"]), (200, "image/jpeg"))
        b = bild(daten)
        self.assertEqual(max(b.get_width(), b.get_height()), min(200, max(
            GdkPixbuf.Pixbuf.get_file_info(media_path_full(self.db, m.get_path()))[1:])))
        s, daten, _ = self.anfrage(f"/api/media/{m.handle}/cropped/10/10/60/80/thumbnail/100", square="true")
        b = bild(daten)
        self.assertEqual(b.get_width(), b.get_height())
        s, daten, kopf = self.anfrage(f"/api/media/{m.handle}/file")
        self.assertEqual(daten, open(media_path_full(self.db, m.get_path()), "rb").read())
        self.assertEqual(kopf["Content-Type"], m.get_mime_type())
        del GLib

    def test_bild_ohne_anmeldung_nicht(self):
        m = next(self.db.iter_media())
        with self.assertRaises(Fehler) as f:
            self.dienst.bearbeite("GET", f"/api/media/{m.handle}/thumbnail/200", {}, b"")
        self.assertEqual(f.exception.status, 401)


if __name__ == "__main__":
    unittest.main()
