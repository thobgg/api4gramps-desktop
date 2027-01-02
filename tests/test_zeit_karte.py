#
# Mobile Access - shares the family tree open in Gramps Desktop with the Android app gwAnd
#
# Copyright (C) 2027  Thomas Bugge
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
"""What the timeline over the tree and the map of gwAnd 1.10 ask for (server features "timeline" and "map").

Run: GRAMPSHOME=<folder with a tree> MA_BAUM=<name> python3 -m unittest tests/test_zeit_karte.py
The comparison with Gramps Web needs, like tests/test_nachschlagen.py, a local tree that is an export of the tree on
the server, and MA_WEB_URL, MA_WEB_USER, MA_WEB_PASSFILE. It only reads on the server.

Known difference, left out of the comparison: a date that is only a text loses its quality in the export the local
tree comes from.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_listen_suche import Lokal, gleichbar  # noqa: E402
from test_nachschlagen import URL, Web  # noqa: E402

ZEIT = "gramps_id,handle,date,type,place"
PERSON = dict(keys="handle,event_ref_list,extended", extend="family_list")


def regel(name, *werte):
    return json.dumps({"rules": [{"name": name, "values": list(werte)}]})


def handles_in(handles):
    return regel("MatchesQuery", "handle in [" + ",".join(f'"{h}"' for h in handles) + "]")


class ZeitleisteTest(Lokal):
    def test_merkmale(self):
        merkmale = self.frage("/api/metadata/")[1]["server"]["features"]
        self.assertIn("timeline", merkmale)
        self.assertIn("map", merkmale)

    def test_alle_ereignisse_in_einer_antwort(self):
        status, liste, gesamt = self.frage("/api/events/", keys=ZEIT)
        self.assertEqual(status, 200)
        self.assertEqual(len(liste), self.db.get_number_of_events())
        self.assertEqual(int(gesamt), len(liste))
        self.assertTrue(all(set(e) == set(ZEIT.split(",")) for e in liste))
        ev = self.db.get_event_from_handle(liste[0]["handle"])
        self.assertEqual(liste[0]["type"], ev.get_type().xml_str())  # the English base name
        self.assertEqual(liste[0]["date"]["sortval"], ev.get_date_object().get_sort_value())
        self.assertEqual(liste[0]["place"], ev.get_place_handle() or "")

    def test_beschriftung_in_der_sprache(self):
        ref = self.person.get_event_ref_list()[0]
        andere = self.person.get_event_ref_list()[1]
        q = dict(rules=handles_in([ref.ref, andere.ref]), profile="self", keys="handle,gramps_id,profile")
        status, de, _ = self.frage("/api/events/", locale="de", **q)
        _, en, _ = self.frage("/api/events/", locale="en", **q)
        self.assertEqual(status, 200)
        self.assertEqual([e["handle"] for e in de], [ref.ref, andere.ref])
        self.assertEqual(set(de[0]), {"handle", "gramps_id", "profile"})
        self.assertEqual(set(de[0]["profile"]), {"date", "place", "place_name", "summary", "type"})
        nachname = self.person.get_primary_name().get_surname()
        self.assertIn(nachname, de[0]["profile"]["summary"])
        self.assertTrue(de[0]["profile"]["summary"].startswith(de[0]["profile"]["type"] + " - "))
        ev = self.db.get_event_from_handle(ref.ref)
        self.assertEqual(en[0]["profile"]["type"], str(ev.get_type().xml_str()))
        if ev.get_type().xml_str() in ("Birth", "Death", "Marriage", "Burial"):
            self.assertNotEqual(de[0]["profile"]["type"], en[0]["profile"]["type"])

    def test_eine_person_nur_mit_dem_gefragten(self):
        status, d, _ = self.frage(f"/api/people/{self.person.handle}", **PERSON)
        self.assertEqual(status, 200)
        self.assertEqual(set(d), {"handle", "event_ref_list", "extended"})
        self.assertEqual(set(d["extended"]), {"families"})
        self.assertEqual([f["handle"] for f in d["extended"]["families"]], self.person.get_family_handle_list())
        self.assertEqual([r["ref"] for r in d["event_ref_list"]], [r.ref for r in self.person.get_event_ref_list()])
        # without keys and with extend=all everything, as before
        _, alles, _ = self.frage(f"/api/people/{self.person.handle}", extend="all")
        self.assertIn("gramps_id", alles)
        self.assertIn("parent_families", alles["extended"])

    def test_vorfahren_und_nachkommen(self):
        kind = next(p for p in self.db.iter_people() if p.get_parent_family_handle_list()
                    and self.db.get_family_from_handle(p.get_parent_family_handle_list()[0]).get_father_handle())
        vater = self.db.get_family_from_handle(kind.get_parent_family_handle_list()[0]).get_father_handle()
        for wert in (100, "100"):  # gwAnd sends the number of generations as a number
            status, vor, _ = self.frage("/api/people/", **PERSON, rules=json.dumps(
                {"rules": [{"name": "IsLessThanNthGenerationAncestorOf", "values": [kind.gramps_id, wert]}]}))
            self.assertEqual(status, 200, vor)
            handles = {p["handle"] for p in vor}
            self.assertIn(vater, handles)
            self.assertIn(kind.handle, handles)  # the person itself belongs to the ancestors, as with Gramps Web
            self.assertEqual(set(vor[0]), {"handle", "event_ref_list", "extended"})
        person = self.db.get_person_from_handle(vater)
        _, nach, _ = self.frage("/api/people/", keys="handle", rules=json.dumps(
            {"rules": [{"name": "IsLessThanNthGenerationDescendantOf", "values": [person.gramps_id, 100]}]}))
        handles = {p["handle"] for p in nach}
        self.assertIn(kind.handle, handles)
        self.assertNotIn(vater, handles)  # but not to the descendants


class KarteTest(Lokal):
    def test_orte_mit_koordinaten(self):
        status, liste, _ = self.frage("/api/places/coordinates/")
        self.assertEqual(status, 200)
        mit = [o for o in self.db.iter_places() if o.get_latitude() and o.get_longitude()]
        self.assertEqual({o["handle"] for o in liste}, {o.handle for o in mit})
        self.assertTrue(liste)
        for o in liste:
            self.assertEqual(set(o), {"handle", "name", "lat", "long"})
            self.assertIsInstance(o["lat"], float)
            self.assertIsInstance(o["long"], float)
            self.assertTrue(-90 <= o["lat"] <= 90 and -180 <= o["long"] <= 180)
            self.assertIn(self.db.get_place_from_handle(o["handle"]).get_name().get_value(), o["name"])

    def test_umschlossene_orte(self):
        ort = next(iter(self.db.iter_places()))
        status, liste, _ = self.frage("/api/places/", rules=regel("IsEnclosedBy", ort.gramps_id, "1"), keys="handle")
        self.assertEqual(status, 200, liste)
        self.assertIn({"handle": ort.handle}, liste)
        unten = {o.handle for o in self.db.iter_places() if any(r.ref == ort.handle for r in o.get_placeref_list())}
        self.assertTrue(unten <= {o["handle"] for o in liste})
        _, ohne, _ = self.frage("/api/places/", rules=regel("IsEnclosedBy", ort.gramps_id, "0"), keys="handle")
        self.assertNotIn({"handle": ort.handle}, ohne)
        self.assertEqual(self.frage("/api/places/", rules=regel("GibtEsNicht", "x"))[0], 404)
        # the older place requests keep their answers
        status, nach_handle, _ = self.frage("/api/places/", rules=handles_in([ort.handle]), keys="handle")
        self.assertEqual((status, nach_handle), (200, [{"handle": ort.handle}]))

    def test_uebersetzungen(self):
        status, liste, _ = self.frage("/api/translations/de", strings=json.dumps(["Birth", "Death", "Kein Wort von Gramps"]))
        self.assertEqual(status, 200)
        self.assertEqual(liste, [{"original": "Birth", "translation": "Geburt"}, {"original": "Death", "translation": "Tod"},
                                 {"original": "Kein Wort von Gramps", "translation": "Kein Wort von Gramps"}])
        self.assertEqual(self.frage("/api/translations/en", strings='["Birth"]')[1],
                         [{"original": "Birth", "translation": "Birth"}])
        self.assertEqual(self.frage("/api/translations/xx", strings='["Birth"]')[0], 404)
        self.assertEqual(self.frage("/api/translations/de", strings="Birth")[0], 422)
        self.assertEqual(self.frage("/api/translations/de")[1], [])


def ohne_textdatum(x):
    """A date that is only a text: its quality is lost in the export the local tree comes from."""
    for e in x:
        if isinstance(e.get("date"), dict) and e["date"].get("modifier") == 6:
            e["date"]["quality"] = 0
    return x


@unittest.skipUnless(URL, "MA_WEB_URL nicht gesetzt")
class VergleichTest(Lokal):
    maxDiff = 3000

    @classmethod
    def setUpClass(cls):
        cls.web = Web.eine()
        status, liste, _ = cls.web.anfrage("GET", "/api/places/", {"keys": "handle"})
        assert status == 200, liste
        cls.orte_web = {o["handle"] for o in liste}

    def setUp(self):
        super().setUp()
        if {o.handle for o in self.db.iter_places()} != self.orte_web:
            self.skipTest("Der lokale Testbaum ist kein Export des Baums auf dem Server")

    def beide(self, pfad, web_q=None, **q):
        sw, w, _ = self.web.anfrage("GET", pfad, web_q if web_q is not None else q)
        sm, m, _ = self.frage(pfad, **q)
        self.assertEqual(sm, sw, (pfad, q, m if sm != 200 else w))
        if sw == 200:
            self.assertEqual(gleichbar(json.loads(json.dumps(m))), gleichbar(w), (pfad, q))
        return w

    def test_alle_ereignisse(self):
        _, w, _ = self.web.anfrage("GET", "/api/events/", {"keys": ZEIT})
        _, m, _ = self.frage("/api/events/", keys=ZEIT)
        self.assertEqual(gleichbar(ohne_textdatum(json.loads(json.dumps(m)))), gleichbar(ohne_textdatum(w)))

    def test_beschriftungen(self):
        handles = [e.handle for e in list(self.db.iter_events())[:40]]
        for sprache in ("de", "en"):
            q = dict(profile="self", locale=sprache, keys="handle,gramps_id,profile")
            # Gramps Web is asked with "handles", Mobile Access with the filter gwAnd uses for it
            sw, w, _ = self.web.anfrage("GET", "/api/events/", dict(q, handles=",".join(handles)))
            sm, m, _ = self.frage("/api/events/", rules=handles_in(handles), **q)
            self.assertEqual((sm, sw), (200, 200))
            nach = {e["handle"]: e for e in w}
            self.assertEqual(gleichbar(json.loads(json.dumps(m))), gleichbar([nach[h] for h in handles]), sprache)

    def test_person_und_regeln(self):
        haupt = self.db.get_person_from_gramps_id("I0001")
        self.beide(f"/api/people/{haupt.handle}", **PERSON)
        for name in ("IsLessThanNthGenerationAncestorOf", "IsLessThanNthGenerationDescendantOf"):
            for gid in ("I0001", "I0063"):
                self.beide("/api/people/", **PERSON,
                           rules=json.dumps({"rules": [{"name": name, "values": [gid, 100]}]}))

    def test_orte(self):
        w = self.beide("/api/places/coordinates/")
        self.assertTrue(w)
        for ort in list(self.db.iter_places())[:5]:
            for mit in ("1", "0"):
                self.beide("/api/places/", rules=regel("IsEnclosedBy", ort.gramps_id, mit), keys="handle")

    def test_uebersetzungen(self):
        woerter = json.dumps(["Birth", "Death", "Christening", "Burial", "Marriage", "Residence", "Militärdienst",
                              "Immigration"])
        for sprache in ("de", "en", "fr"):
            self.beide(f"/api/translations/{sprache}", strings=woerter)
        self.assertEqual(self.web.anfrage("GET", "/api/translations/xx", {"strings": woerter})[0], 404)
        self.assertEqual(self.frage("/api/translations/xx", strings=woerter)[0], 404)


if __name__ == "__main__":
    unittest.main()
