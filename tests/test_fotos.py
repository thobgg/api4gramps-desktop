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
"""Photos from gwAnd: a picture for a person arrives as a proposal and reaches the tree only with "Accept".

Run: GRAMPSHOME=<folder with a test tree> MA_BAUM=<tree name> python3 -m unittest tests/test_fotos.py
"""
import os
import sys
import unittest
from urllib.parse import quote

import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_vorschlaege import Grundlage  # noqa: E402
import vorschlaege as vmod  # noqa: E402
from webapi import Fehler, rumpf_lesen  # noqa: E402


def bild(art="jpeg", kante=40):
    puffer = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, kante, kante)
    puffer.fill(0x336699FF)
    return bytes(puffer.save_to_bufferv(art, [], [])[1])


class FotoTest(Grundlage):
    def setUp(self):
        super().setUp()
        self.medien = os.path.join(self.tmp, "medien")
        os.makedirs(self.medien)
        self.db.set_mediapath(self.medien)

    def senden(self, daten, person=None, **q):
        pfad = "/api/desktop/media/?person=" + (person or self.person.handle) + "".join(
            f"&{k}={quote(str(v))}" for k, v in q.items())
        try:
            return self.dienst.bearbeite("POST", pfad, {"Authorization": f"Bearer {self.token}",
                                                         "Content-Type": "image/jpeg"}, daten)
        except Fehler as e:
            return e.status, {"message": e.text}, {}

    def test_merkmal_und_grenze(self):
        server = self.anfrage("GET", "/api/metadata/")[1]["server"]
        self.assertIn("media_upload", server["features"])
        self.assertEqual(server["max_upload"], 4 * 1024 * 1024)
        import re
        self.assertTrue(re.fullmatch(r"\d+\.\d+\.\d+", server["version"]), server["version"])

    def test_wartet_und_aendert_nichts(self):
        vorher = len(self.person.get_media_list())
        medien = self.db.get_number_of_media()
        status, antwort, _ = self.senden(bild(), desc="Grabstein in Celle")
        self.assertEqual(status, 201)
        v = self.v.liste[0]
        self.assertEqual(antwort, {"proposal": v["id"]})
        self.assertTrue(os.path.exists(self.v.foto_pfad(v)))
        self.assertEqual(os.listdir(self.medien), [])
        self.assertEqual(self.db.get_number_of_media(), medien)
        self.assertEqual(len(self.db.get_person_from_handle(self.person.handle).get_media_list()), vorher)
        wartet = self.anfrage("GET", "/api/desktop/proposals/")[1][0]
        self.assertEqual(wartet["people"], [self.person.handle])
        self.assertEqual(len(wartet["lines"]), 1)
        self.assertIn("Grabstein in Celle", wartet["lines"][0])

    def test_uebernehmen_und_zurueckholen(self):
        vorher = [r.ref for r in self.person.get_media_list()]
        self.senden(bild(), desc="Grabstein")
        v = self.v.liste[0]
        wartend = self.v.foto_pfad(v)
        self.assertIsNone(self.v.pruefen(self.db, v))
        self.v.uebernehmen(self.db, v["id"])
        person = self.db.get_person_from_handle(self.person.handle)
        refs = [r.ref for r in person.get_media_list()]
        self.assertEqual(refs[:-1], vorher)
        medium = self.db.get_media_from_handle(refs[-1])
        self.assertEqual((medium.get_description(), medium.get_mime_type()), ("Grabstein", "image/jpeg"))
        self.assertTrue(medium.gramps_id)
        self.assertTrue(medium.get_path().startswith("gwAnd" + os.sep))
        self.assertFalse(os.path.isabs(medium.get_path()))
        datei = os.path.join(self.medien, medium.get_path())
        self.assertEqual(open(datei, "rb").read(), bild())
        self.assertTrue(medium.get_checksum())
        self.assertFalse(os.path.exists(wartend))
        # gwAnd can read it like any other picture of the tree
        status, daten, kopf = self.dienst.bearbeite("GET", f"/api/media/{medium.handle}/file/",
                                                    {"Authorization": f"Bearer {self.token}"}, b"")
        self.assertEqual((status, bytes(daten)), (200, bild()))
        self.v.zurueckholen(self.db, v["id"])
        self.assertFalse(self.db.has_media_handle(medium.handle))
        self.assertEqual([r.ref for r in self.db.get_person_from_handle(self.person.handle).get_media_list()], vorher)
        self.assertTrue(os.path.exists(datei))  # the file stays, as when Gramps removes a media object

    def test_hauptbild_steht_vorn(self):
        self.senden(bild(), desc="eins")
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        self.senden(bild(kante=50), primary=1)
        v = self.v.liste[0]
        self.assertNotIn(":", vmod.Vorschlaege.zeilen(v)[0])  # readable without a description
        self.v.uebernehmen(self.db, v["id"])
        person = self.db.get_person_from_handle(self.person.handle)
        erstes = self.db.get_media_from_handle(person.get_media_list()[0].ref)
        self.assertEqual(open(os.path.join(self.medien, erstes.get_path()), "rb").read(), bild(kante=50))
        self.assertTrue(erstes.get_description())  # without a description Gramps shows the file name
        self.assertEqual(len(os.listdir(os.path.join(self.medien, "gwAnd"))), 2)

    def test_abgelehnt(self):
        self.assertEqual(self.senden(bild(), person="0123abcd")[0], 404)
        self.assertEqual(self.senden(bild("png"))[0], 415)
        self.assertEqual(self.senden(b"kein Bild")[0], 415)
        self.assertEqual(self.senden(b"")[0], 415)
        self.assertEqual(self.senden(bild()[:200])[0], 415)
        self.assertEqual(self.senden(bild(), desc="x" * 501)[0], 422)
        self.assertEqual(self.senden(bild(), primary="ja")[0], 422)
        self.assertEqual(self.dienst.bearbeite.__self__ and self.senden(bild() + b"\0" * vmod.FOTO_MAX)[0], 413)
        try:
            self.dienst.bearbeite("POST", f"/api/desktop/media/?person={self.person.handle}", {}, bild())
            self.fail("without sign-in")
        except Fehler as e:
            self.assertEqual(e.status, 401)
        self.assertEqual(self.v.liste, [])
        self.assertFalse(os.path.exists(os.path.join(self.ablage, "fotos")) and os.listdir(os.path.join(self.ablage, "fotos")))

    def test_grenze_des_rumpfs(self):
        import io

        def lesen(pfad, laenge):
            return rumpf_lesen({"Content-Length": str(laenge)}, io.BytesIO(b"x" * 10), pfad)
        lesen("/api/desktop/media/?person=ab", vmod.FOTO_MAX)
        for pfad, laenge in (("/api/desktop/media/", vmod.FOTO_MAX + 1), ("/api/objects/", 1024 * 1024 + 1),
                             ("/api/objects/?x=/api/desktop/media", 1024 * 1024 + 1)):
            with self.assertRaises(Fehler) as f:
                lesen(pfad, laenge)
            self.assertEqual(f.exception.status, 413)

    def test_hoechstens_zwanzig_warten(self):
        for _ in range(vmod.FOTOS_HOECHSTENS):
            self.assertEqual(self.senden(bild())[0], 201)
        self.assertEqual(self.senden(bild())[0], 409)
        self.v.verwerfen(self.v.liste[0]["id"])
        self.assertEqual(self.senden(bild())[0], 201)

    def test_verwerfen_und_wiederherstellen(self):
        self.senden(bild())
        v = self.v.liste[0]
        self.v.verwerfen(v["id"])
        self.assertTrue(os.path.exists(self.v.foto_pfad(v)))
        self.v.wiederherstellen(v["id"])
        self.assertIsNone(self.v.pruefen(self.db, v))
        self.v.verwerfen(v["id"])
        os.remove(self.v.foto_pfad(v))
        with self.assertRaises(vmod.Abgelehnt):
            self.v.wiederherstellen(v["id"])

    def test_verworfene_bilder_bleiben_begrenzt(self):
        for _ in range(vmod.FOTOS_HOECHSTENS + 3):
            self.senden(bild())
            self.v.verwerfen(self.v.liste[0]["id"])
        self.assertEqual(len(os.listdir(os.path.join(self.ablage, "fotos"))), vmod.FOTOS_HOECHSTENS)

    def test_bild_fehlt_oder_ordner_gesperrt(self):
        self.senden(bild())
        v = self.v.liste[0]
        os.chmod(self.medien, 0o500)
        try:
            with self.assertRaises(vmod.Abgelehnt):
                self.v.uebernehmen(self.db, v["id"])
        finally:
            os.chmod(self.medien, 0o700)
        self.assertEqual(self.v.liste[0]["id"], v["id"])
        self.assertTrue(os.path.exists(self.v.foto_pfad(v)))
        os.remove(self.v.foto_pfad(v))
        self.assertTrue(self.v.pruefen(self.db, v))

    def test_nichts_bleibt_liegen_wenn_schreiben_scheitert(self):
        self.senden(bild())
        v = self.v.liste[0]
        self.db.remove_person(self.person.handle, __import__("gramps.gen.db", fromlist=["DbTxn"]).DbTxn("weg", self.db).__enter__())
        with self.assertRaises(Exception):
            self.v.uebernehmen(self.db, v["id"])
        self.assertFalse(os.path.exists(os.path.join(self.medien, "gwAnd")) and os.listdir(os.path.join(self.medien, "gwAnd")))

    def test_mit_bild_bleibt_alles_aenderbar(self):
        """From 0.5.1 to 0.7.0 every record with a picture was refused: the API shows "no region" as an empty list."""
        import webapi
        for art in ("people", "events", "families"):
            for obj in getattr(self.db, f"iter_{art}")():
                self.assertTrue(vmod.vollstaendig_umkehrbar(obj, webapi.roh(obj)), obj.gramps_id)
        self.person = next(p for p in self.db.iter_people() if p.get_media_list())
        self.assertEqual(self.ereignis_vorschlagen("abcdef0123456789")[0], 200)
        vorher = [(r.ref, r.rect) for r in self.person.get_media_list()]
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        nachher = self.db.get_person_from_handle(self.person.handle)
        self.assertEqual([(r.ref, r.rect) for r in nachher.get_media_list()], vorher)

    def test_alte_wege_bleiben_abgelehnt(self):
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        person["media_list"] = list(reversed(person["media_list"])) + [{"_class": "MediaRef", "ref": "ab", "rect": []}]
        self.assertEqual(self.anfrage("PUT", f"/api/people/{self.person.handle}", person)[0], 422)
        self.assertEqual(self.anfrage("GET", "/api/media/ab12/face_detection")[0], 501)


if __name__ == "__main__":
    unittest.main()
