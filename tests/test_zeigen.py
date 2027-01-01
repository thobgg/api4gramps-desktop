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
"""The list "look at this" that Gramps Desktop fills for the phone.

Run: GRAMPSHOME=<folder with a test tree> MA_BAUM=<tree name> python3 -m unittest tests/test_zeigen.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_vorschlaege import Grundlage  # noqa: E402
import zeigen  # noqa: E402


class ZeigenTest(Grundlage):
    def setUp(self):
        super().setUp()
        self.z = zeigen.Zeigen(self.db.get_dbid(), ordner=self.ablage)
        self.dienst.zeigen = self.z

    def holen(self):
        status, antwort, _ = self.anfrage("GET", "/api/desktop/lookat/")
        self.assertEqual(status, 200)
        return antwort

    def test_leer_und_merkmal(self):
        self.assertEqual(self.holen(), {"version": 0, "items": []})
        self.dienst.zeigen = None  # the service without a Gramplet
        self.assertEqual(self.holen(), {"version": 0, "items": []})
        self.assertIn("lookat", self.anfrage("GET", "/api/metadata/")[1]["server"]["features"])

    def test_jede_art_mit_namen(self):
        from gramps.gen.display.name import displayer as namen
        for art, (_nav, name) in zeigen.ARTEN.items():
            obj = next(iter(getattr(self.db, f"iter_{'people' if name == 'person' else name + 's' if name not in ('family', 'repository', 'media') else {'family': 'families', 'repository': 'repositories', 'media': 'media'}[name]}")()), None)
            if obj is None:
                continue
            self.assertTrue(self.z.hinzu(self.db, art, obj.handle), art)
            oben = self.holen()["items"][0]
            self.assertEqual((oben["object_type"], oben["handle"], oben["gramps_id"]), (art, obj.handle, obj.gramps_id))
            self.assertEqual(set(oben), {"id", "object_type", "handle", "gramps_id", "title", "added"})
            self.assertIsInstance(oben["title"], str)
        self.z.hinzu(self.db, "person", self.person.handle)
        self.assertEqual(self.holen()["items"][0]["title"], namen.display(self.person))
        fam = next(f for f in self.db.iter_families() if f.get_father_handle() and f.get_mother_handle())
        self.z.hinzu(self.db, "family", fam.handle)
        self.assertIn(" ⚭ ", self.holen()["items"][0]["title"])

    def test_reihenfolge_version_und_doppelte(self):
        leute = [p for _, p in zip(range(3), self.db.iter_people())]
        for p in leute:
            self.z.hinzu(self.db, "person", p.handle)
        a = self.holen()
        self.assertEqual([e["handle"] for e in a["items"]], [p.handle for p in reversed(leute)])  # newest first
        self.assertEqual(a["version"], 3)
        self.z.hinzu(self.db, "person", leute[0].handle)  # on the list already: moves to the top, stays once
        b = self.holen()
        self.assertEqual([e["handle"] for e in b["items"]], [leute[0].handle, leute[2].handle, leute[1].handle])
        self.assertEqual(b["version"], 4)
        self.z.entfernen(b["items"][1]["id"])
        self.assertEqual(len(self.holen()["items"]), 2)
        self.z.entfernen("gibtesnicht")
        self.assertEqual(self.holen()["version"], 5)  # nothing removed, nothing changed
        self.z.leeren()
        self.assertEqual(self.holen(), {"version": 6, "items": []})
        self.z.leeren()
        self.assertEqual(self.holen()["version"], 6)

    def test_unbekanntes_und_geloeschtes(self):
        from gramps.gen.db import DbTxn
        from gramps.gen.lib import Note
        self.assertFalse(self.z.hinzu(self.db, "person", "abcdef"))
        self.assertFalse(self.z.hinzu(self.db, "quatsch", self.person.handle))
        self.assertFalse(self.z.hinzu(self.db, "person", None))
        with DbTxn("Notiz", self.db) as trans:
            notiz = Note("Eine Notiz nur für diesen Test. " * 5)
            self.db.add_note(notiz, trans)
        self.assertTrue(self.z.hinzu(self.db, "note", notiz.handle))
        self.assertLessEqual(len(self.holen()["items"][0]["title"]), 80)
        with DbTxn("weg", self.db) as trans:
            self.db.remove_note(notiz.handle, trans)
        self.assertEqual(self.holen()["items"], [])  # deleted in Gramps: no longer shown

    def test_bleibt_nach_neustart_und_ist_begrenzt(self):
        self.z.hinzu(self.db, "person", self.person.handle)
        neu = zeigen.Zeigen(self.db.get_dbid(), ordner=self.ablage)
        self.assertEqual((neu.version, [e["handle"] for e in neu.eintraege]), (1, [self.person.handle]))
        with open(neu.datei, "w") as f:
            f.write("{kaputt")
        self.assertEqual(zeigen.Zeigen(self.db.get_dbid(), ordner=self.ablage).eintraege, [])
        for e in list(self.db.iter_events())[:zeigen.HOECHSTENS + 5]:
            self.z.hinzu(self.db, "event", e.handle)
        self.assertEqual(len(self.holen()["items"]), zeigen.HOECHSTENS)

    def test_ohne_anmeldung_nichts(self):
        from webapi import Fehler
        with self.assertRaises(Fehler) as f:
            self.dienst.bearbeite("GET", "/api/desktop/lookat/", {}, b"")
        self.assertEqual(f.exception.status, 401)

    def test_beobachter(self):
        gerufen = []
        self.z.beobachter.append(lambda: gerufen.append(1))
        self.z.hinzu(self.db, "person", self.person.handle)
        self.z.leeren()
        self.assertEqual(len(gerufen), 2)


if __name__ == "__main__":
    unittest.main()
