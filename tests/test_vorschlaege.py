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
Tests der Vorschlagslogik gegen einen echten Gramps-Baum (Kopie, wird nicht verändert).

Aufruf: GRAMPSHOME=<Ordner mit Testbaum> MA_BAUM=<Baumname> python3 -m unittest tests/test_vorschlaege.py
Der Baum wird je Test in einen eigenen GRAMPSHOME kopiert.
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "MobileAccess"))

from gramps.gen.db import DbTxn  # noqa: E402
from gramps.gen.db.utils import make_database  # noqa: E402
from gramps.gen.lib import Attribute, AttributeType, Person  # noqa: E402
from gramps.gen.lib.json_utils import object_to_dict  # noqa: E402

import vorschlaege as vmod  # noqa: E402
from vorschlaege import Abgelehnt, Vorschlaege  # noqa: E402
from webapi import Dienst, roh  # noqa: E402

QUELLE = os.environ["GRAMPSHOME"]
BAUM = os.environ.get("MA_BAUM", "Falkenrath")


def ohne_change(d):
    return {k: v for k, v in d.items() if k != "change"}


class Grundlage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        shutil.copytree(os.path.join(QUELLE, "gramps", "grampsdb"), os.path.join(self.tmp, "grampsdb"))
        ordner = next(os.path.join(self.tmp, "grampsdb", d) for d in os.listdir(os.path.join(self.tmp, "grampsdb"))
                      if open(os.path.join(self.tmp, "grampsdb", d, "name.txt")).read().strip() == BAUM)
        for f in ("lock",):
            if os.path.exists(os.path.join(ordner, f)):
                os.remove(os.path.join(ordner, f))
        self.db = make_database(open(os.path.join(ordner, "database.txt")).read().strip())
        self.db.load(ordner)
        self.ablage = os.path.join(self.tmp, "ablage")
        self.v = Vorschlaege(self.db.get_dbid(), ordner=self.ablage)
        self.dienst = Dienst(self.db, "pw", BAUM, self.v)
        _, a, _ = self.dienst.bearbeite("POST", "/api/token/", {}, json.dumps({"password": "pw"}).encode())
        self.token = a["access_token"]
        self.person = next(p for p in self.db.iter_people() if len(p.get_event_ref_list()) >= 2)
        self.erlaubt = copy.deepcopy(vmod.ERLAUBT)

    def tearDown(self):
        vmod.ERLAUBT.clear()
        vmod.ERLAUBT.update(self.erlaubt)
        self.db.close()
        shutil.rmtree(self.tmp)

    # Hilfen: so, wie gwAnd schreibt
    def anfrage(self, methode, pfad, rumpf=None):
        from webapi import Fehler
        try:
            return self.dienst.bearbeite(methode, pfad, {"Authorization": f"Bearer {self.token}"},
                                         json.dumps(rumpf).encode() if rumpf is not None else b"")
        except Fehler as e:
            return e.status, {"message": e.text}, {}

    def neues_ereignis(self, handle, typ="Occupation", jahr=1850, text="Test"):
        return {"_class": "Event", "handle": handle, "gramps_id": "", "type": typ, "description": text,
                "date": {"_class": "Date", "calendar": 0, "modifier": 0, "quality": 0,
                         "dateval": [0, 0, jahr, False], "sortval": 0, "newyear": 0, "text": "", "year": jahr},
                "place": "", "citation_list": [], "note_list": [], "media_list": [], "attribute_list": [],
                "tag_list": [], "private": False}

    def ereignis_vorschlagen(self, handle, **kw):
        status, _, _ = self.anfrage("POST", "/api/objects/", [self.neues_ereignis(handle, **kw)])
        self.assertEqual(status, 201)
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        person["event_ref_list"].append({"_class": "EventRef", "ref": handle, "role": "Primary",
                                         "private": False, "citation_list": [], "note_list": [],
                                         "attribute_list": []})
        return self.anfrage("PUT", f"/api/people/{self.person.handle}", person)

    def wie_gwand(self, handle, typ):
        """Genau wie gwAnd (Schreibhilfe.ereignisAnPerson): knapper Verweis, bei erster Geburt auch der Index."""
        self.anfrage("POST", "/api/objects/", [self.neues_ereignis(handle, typ=typ, jahr=1700)])
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        n = len(person["event_ref_list"])
        person["event_ref_list"].append({"_class": "EventRef", "ref": handle, "role": "Primary"})
        if typ == "Birth" and person["birth_ref_index"] < 0:
            person["birth_ref_index"] = n
        return self.anfrage("PUT", f"/api/people/{self.person.handle}", person)

    def frisch(self):
        return self.db.get_person_from_handle(self.person.handle)


class Tests(Grundlage):
    def test_ereignis_wird_vorschlag_und_nicht_geschrieben(self):
        vorher = object_to_dict(self.frisch())
        status, _, _ = self.ereignis_vorschlagen("e1")
        self.assertEqual(status, 200)
        self.assertEqual(object_to_dict(self.frisch()), vorher)
        self.assertFalse(self.db.has_event_handle("e1"))
        self.assertEqual(len(self.v.liste), 1)
        self.assertTrue(os.path.exists(os.path.join(self.ablage, "vorschlaege.json")))

    def test_uebernehmen_schreibt_und_protokolliert(self):
        self.ereignis_vorschlagen("e1")
        vid = self.v.liste[0]["id"]
        self.v.uebernehmen(self.db, vid)
        self.assertTrue(self.db.has_event_handle("e1"))
        self.assertIn("e1", [r.ref for r in self.frisch().get_event_ref_list()])
        self.assertEqual(self.v.liste, [])
        e = self.v.protokoll_eintraege(vid)
        self.assertEqual(e[-1]["aktion"], "uebernommen")
        self.assertIsNone(next(o for o in e[-1]["objekte"] if o["handle"] == "e1")["vorher"])

    def test_zwei_ereignisse_nacheinander(self):
        self.ereignis_vorschlagen("e1", jahr=1840)
        self.ereignis_vorschlagen("e2", jahr=1860)
        for v in list(self.v.liste):
            self.v.uebernehmen(self.db, v["id"])
        refs = [r.ref for r in self.frisch().get_event_ref_list()]
        self.assertIn("e1", refs)
        self.assertIn("e2", refs)

    def test_aenderungen_in_gramps_bleiben_erhalten(self):
        self.ereignis_vorschlagen("e1")
        with DbTxn("anderswo", self.db) as trans:
            p = self.frisch()
            a = Attribute()
            a.set_type(AttributeType.NICKNAME)
            a.set_value("Hannes")
            p.add_attribute(a)
            self.db.commit_person(p, trans)
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        p = self.frisch()
        self.assertIn("Hannes", [a.get_value() for a in p.get_attribute_list()])
        self.assertIn("e1", [r.ref for r in p.get_event_ref_list()])

    def test_erste_geburt_wie_gwand(self):
        with DbTxn("ohne Geburt", self.db) as trans:
            p = self.frisch()
            p.set_birth_ref(None)
            self.db.commit_person(p, trans)
        status, antwort, _ = self.wie_gwand("g1", "Birth")
        self.assertEqual(status, 200, antwort)
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        p = self.frisch()
        self.assertEqual(p.get_birth_ref().ref, "g1")
        refs = p.get_event_ref_list()
        pos = [r.ref for r in refs].index("g1")
        datiert = [i for i, r in enumerate(refs)
                   if r.ref != "g1" and self.db.get_event_from_handle(r.ref).get_date_object().get_sort_value()]
        self.assertTrue(datiert and pos < min(datiert))  # 1700 ist früher als alle datierten Ereignisse

    def test_alter_beim_neuen_tod_wird_angezeigt(self):
        self.anfrage("POST", "/api/objects/", [self.neues_ereignis("t1", typ="Death", jahr=2023)])
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        person["event_ref_list"].append({"_class": "EventRef", "ref": "t1", "role": "Primary", "attribute_list": [
            {"_class": "Attribute", "type": {"_class": "AttributeType", "value": 10, "string": ""}, "value": "62y"}]})
        status, a, _ = self.anfrage("PUT", f"/api/people/{self.person.handle}", person)
        self.assertEqual(status, 200, a)
        self.assertIn("62y", " ".join(Vorschlaege.zeilen(self.v.liste[0])))

    def test_veralteter_stand_wird_abgelehnt(self):
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        person["change"] = person["change"] - 1
        status, _, _ = self.anfrage("PUT", f"/api/people/{self.person.handle}", person)
        self.assertEqual(status, 409)
        self.assertEqual(self.v.liste, [])

    def test_nicht_erlaubte_aenderung_abgelehnt(self):
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        person["private"] = not person["private"]
        status, _, _ = self.anfrage("PUT", f"/api/people/{self.person.handle}", person)
        self.assertEqual(status, 422)
        self.assertEqual(self.v.liste, [])

    def test_konflikt_bei_setzen_schreibt_nichts(self):
        vmod.ERLAUBT["Person"] = {"gender": {"setzen"}}
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        alt = person["gender"]
        person["gender"] = Person.FEMALE if alt != Person.FEMALE else Person.MALE
        status, _, _ = self.anfrage("PUT", f"/api/people/{self.person.handle}", person)
        self.assertEqual(status, 200)
        with DbTxn("anderswo", self.db) as trans:
            p = self.frisch()
            p.set_gender(Person.UNKNOWN)
            self.db.commit_person(p, trans)
        vorher = object_to_dict(self.frisch())
        with self.assertRaises(Abgelehnt):
            self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        self.assertEqual(object_to_dict(self.frisch()), vorher)
        self.assertEqual(len(self.v.liste), 1)

    def test_setzen_ohne_konflikt(self):
        vmod.ERLAUBT["Person"] = {"gender": {"setzen"}}
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        ziel = Person.FEMALE if person["gender"] != Person.FEMALE else Person.MALE
        person["gender"] = ziel
        self.anfrage("PUT", f"/api/people/{self.person.handle}", person)
        vorher = ohne_change(object_to_dict(self.frisch()))
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        nachher = ohne_change(object_to_dict(self.frisch()))
        self.assertEqual(nachher["gender"], ziel)
        vorher["gender"] = ziel
        self.assertEqual(nachher, vorher)  # sonst nichts verändert

    def test_setzen_der_liste_bei_wartendem_anhaengen_abgelehnt(self):
        self.ereignis_vorschlagen("e1")
        def neu(p):
            refs = p["event_ref_list"]
            refs[0], refs[1] = refs[1], refs[0]
        status, _, _ = self.person_put(neu)
        self.assertEqual(status, 409)

    def test_neustart_behaelt_vorschlaege(self):
        self.ereignis_vorschlagen("e1")
        v2 = Vorschlaege(self.db.get_dbid(), ordner=self.ablage)
        self.assertEqual(len(v2.liste), 1)
        v2.uebernehmen(self.db, v2.liste[0]["id"])
        self.assertTrue(self.db.has_event_handle("e1"))

    def test_verwerfen_und_wiederherstellen(self):
        self.ereignis_vorschlagen("e1")
        vid = self.v.liste[0]["id"]
        self.v.verwerfen(vid)
        self.assertEqual(self.v.liste, [])
        self.assertEqual(self.v.verlauf[0]["status"], "verworfen")
        self.v.wiederherstellen(vid)
        self.assertEqual(len(self.v.liste), 1)

    def test_zurueckholen_nach_neustart(self):
        vorher = ohne_change(object_to_dict(self.frisch()))
        self.ereignis_vorschlagen("e1")
        vid = self.v.liste[0]["id"]
        self.v.uebernehmen(self.db, vid)
        v2 = Vorschlaege(self.db.get_dbid(), ordner=self.ablage)
        v2.zurueckholen(self.db, vid)
        self.assertFalse(self.db.has_event_handle("e1"))
        self.assertEqual(ohne_change(object_to_dict(self.frisch())), vorher)

    def test_zurueckholen_verweigert_nach_aenderung(self):
        self.ereignis_vorschlagen("e1")
        vid = self.v.liste[0]["id"]
        self.v.uebernehmen(self.db, vid)
        with DbTxn("anderswo", self.db) as trans:
            p = self.frisch()
            p.set_privacy(not p.get_privacy())
            self.db.commit_person(p, trans)
        stand = object_to_dict(self.frisch())
        with self.assertRaises(Abgelehnt):
            self.v.zurueckholen(self.db, vid)
        self.assertEqual(object_to_dict(self.frisch()), stand)
        self.assertTrue(self.db.has_event_handle("e1"))

    def test_gramps_rueckgaengig(self):
        vorher = ohne_change(object_to_dict(self.frisch()))
        self.ereignis_vorschlagen("e1")
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        self.db.undo()
        self.assertFalse(self.db.has_event_handle("e1"))
        self.assertEqual(ohne_change(object_to_dict(self.frisch())), vorher)

    def test_doppelt_uebernehmen_unmoeglich(self):
        self.ereignis_vorschlagen("e1")
        v = self.v.liste[0]
        kopie = copy.deepcopy(v)
        self.v.uebernehmen(self.db, v["id"])
        self.assertIsNotNone(self.v.pruefen(self.db, kopie))

    def test_offenes_bearbeitungsfenster_verhindert_uebernehmen(self):
        self.ereignis_vorschlagen("e1")
        vid = self.v.liste[0]["id"]
        self.v.editor_offen = lambda h: h == self.person.handle
        vorher = object_to_dict(self.frisch())
        with self.assertRaises(Abgelehnt):
            self.v.uebernehmen(self.db, vid)
        self.assertEqual(object_to_dict(self.frisch()), vorher)
        self.assertFalse(self.db.has_event_handle("e1"))
        self.v.editor_offen = None
        self.v.uebernehmen(self.db, vid)
        self.v.editor_offen = lambda h: h == self.person.handle
        with self.assertRaises(Abgelehnt):
            self.v.zurueckholen(self.db, vid)
        self.assertTrue(self.db.has_event_handle("e1"))

    # ── Stufe 1 ─────────────────────────────────────────────────────────
    def person_put(self, aendern):
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        aendern(person)
        return self.anfrage("PUT", f"/api/people/{self.person.handle}", person)

    def eigenes_ereignis(self):
        for r in self.frisch().get_event_ref_list():
            b = list(self.db.find_backlink_handles(r.ref))
            if len(b) == 1:
                return r.ref
        self.skipTest("kein eigenes Ereignis")

    def test_name_und_geschlecht(self):
        def neu(p):
            p["primary_name"]["first_name"] = "Testvorname"
            p["gender"] = Person.UNKNOWN
        status, a, _ = self.person_put(neu)
        self.assertEqual(status, 200, a)
        zeilen = Vorschlaege.zeilen(self.v.liste[0])
        self.assertTrue(any("Testvorname" in z for z in zeilen), zeilen)
        vorher = ohne_change(object_to_dict(self.frisch()))
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        p = self.frisch()
        self.assertEqual(p.get_primary_name().get_first_name(), "Testvorname")
        self.assertEqual(p.get_gender(), Person.UNKNOWN)
        nachher = ohne_change(object_to_dict(p))
        for k in ("primary_name", "gender"):
            nachher.pop(k), vorher.pop(k)
        self.assertEqual(nachher, vorher)

    def test_ereignis_aendern(self):
        h = self.eigenes_ereignis()
        _, ev, _ = self.anfrage("GET", f"/api/events/{h}")
        ev["description"] = "geändert"
        ev["date"] = {"_class": "Date", "calendar": 0, "modifier": 0, "quality": 0, "dateval": [3, 4, 1801, False],
                      "sortval": 0, "newyear": 0, "text": ""}
        status, a, _ = self.anfrage("PUT", f"/api/events/{h}", ev)
        self.assertEqual(status, 200, a)
        self.assertEqual(self.db.get_event_from_handle(h).get_description() == "geändert", False)
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        e = self.db.get_event_from_handle(h)
        self.assertEqual(e.get_description(), "geändert")
        self.assertEqual(e.get_date_object().get_year(), 1801)
        self.assertGreater(e.get_date_object().get_sort_value(), 0)

    def test_unveraendert_zurueckgeschickt_ist_keine_aenderung(self):
        # wie gwAnd: Art als Text, Datum neu aufgebaut (ohne "year", sortval 0), sonst gleich
        h = next(r.ref for r in self.frisch().get_event_ref_list()
                 if self.db.get_event_from_handle(r.ref).get_date_object().get_year() > 0
                 and len(list(self.db.find_backlink_handles(r.ref))) == 1)
        _, ev, _ = self.anfrage("GET", f"/api/events/{h}")
        d = ev["date"]
        ev["date"] = {"_class": "Date", "calendar": d["calendar"], "modifier": d["modifier"], "quality": d["quality"],
                      "newyear": d["newyear"], "text": d["text"], "sortval": 0, "dateval": d["dateval"]}
        status, _, _ = self.anfrage("PUT", f"/api/events/{h}", ev)
        self.assertEqual(status, 200)
        self.assertEqual(self.v.liste, [])

    def test_geteiltes_ereignis_abgelehnt(self):
        h = next(e.handle for e in self.db.iter_events() if len(list(self.db.find_backlink_handles(e.handle))) > 1
                 or any(c == "Family" for c, _ in self.db.find_backlink_handles(e.handle)))
        _, ev, _ = self.anfrage("GET", f"/api/events/{h}")
        ev["description"] = "x"
        status, _, _ = self.anfrage("PUT", f"/api/events/{h}", ev)
        self.assertEqual(status, 422)
        self.assertEqual(self.v.liste, [])

    def test_ort_der_fehlt_abgelehnt(self):
        h = self.eigenes_ereignis()
        _, ev, _ = self.anfrage("GET", f"/api/events/{h}")
        ev["place"] = "gibtesnicht"
        status, _, _ = self.anfrage("PUT", f"/api/events/{h}", ev)
        self.assertEqual(status, 422)

    def test_verschieben(self):
        def neu(p):
            refs = p["event_ref_list"]
            refs[0], refs[1] = refs[1], refs[0]
            for k in ("birth_ref_index", "death_ref_index"):
                if p[k] in (0, 1):
                    p[k] = 1 - p[k]
        status, a, _ = self.person_put(neu)
        self.assertEqual(status, 200, a)
        alt = [r.ref for r in self.frisch().get_event_ref_list()]
        geburt = self.frisch().get_birth_ref().ref if self.frisch().get_birth_ref() else None
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        p = self.frisch()
        self.assertEqual([r.ref for r in p.get_event_ref_list()][:2], [alt[1], alt[0]])
        self.assertEqual(p.get_birth_ref().ref if p.get_birth_ref() else None, geburt)

    def test_alter_am_vorhandenen_verweis(self):
        def neu(p):
            p["event_ref_list"][0]["attribute_list"] = [{"_class": "Attribute", "private": False,
                "type": {"_class": "AttributeType", "value": 10, "string": ""}, "value": "62y",
                "citation_list": [], "note_list": []}]
        status, a, _ = self.person_put(neu)
        self.assertEqual(status, 200, a)
        self.assertIn("62y", " ".join(Vorschlaege.zeilen(self.v.liste[0])))
        self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        ref = self.frisch().get_event_ref_list()[0]
        self.assertEqual([(int(a.get_type()), a.get_value()) for a in ref.get_attribute_list()], [(10, "62y")])

    def test_zwei_vorschlaege_verschiedene_felder(self):
        self.person_put(lambda p: p.__setitem__("gender", Person.UNKNOWN))
        status, a, _ = self.person_put(lambda p: p["primary_name"].__setitem__("first_name", "Zweiter"))
        self.assertEqual(status, 200, a)
        for v in list(self.v.liste):
            self.v.uebernehmen(self.db, v["id"])
        p = self.frisch()
        self.assertEqual((p.get_gender(), p.get_primary_name().get_first_name()), (Person.UNKNOWN, "Zweiter"))

    def test_zwei_vorschlaege_gleiches_feld_abgelehnt(self):
        self.person_put(lambda p: p["primary_name"].__setitem__("first_name", "Erster"))
        status, _, _ = self.person_put(lambda p: p["primary_name"].__setitem__("first_name", "Zweiter"))
        self.assertEqual(status, 409)

    def test_personenfenster_sperrt_ereignis(self):
        h = self.eigenes_ereignis()
        _, ev, _ = self.anfrage("GET", f"/api/events/{h}")
        ev["description"] = "neu"
        self.anfrage("PUT", f"/api/events/{h}", ev)
        self.v.editor_offen = lambda x: x == self.person.handle
        self.assertIsNotNone(self.v.pruefen(self.db, self.v.liste[0]))

    def test_alte_ablage_wird_uebernommen(self):
        alt = os.path.join(self.tmp, "vorschlaege-alt.json")
        with open(alt, "w") as f:
            json.dump([{"id": "x1", "zeit": "2026-12-28 10:00", "art": "ereignis_an_person",
                        "person": self.person.handle, "person_name": "P", "person_stand": self.person.change,
                        "ereignis": self.neues_ereignis("e9"), "rolle": "Primary"}], f)
        v2 = Vorschlaege(self.db.get_dbid(), ordner=os.path.join(self.tmp, "neu"), alt_datei=alt)
        self.assertFalse(os.path.exists(alt))
        self.assertTrue(os.path.exists(alt + ".uebernommen"))
        v2.uebernehmen(self.db, "x1")
        self.assertIn("e9", [r.ref for r in self.frisch().get_event_ref_list()])


if __name__ == "__main__":
    unittest.main()
