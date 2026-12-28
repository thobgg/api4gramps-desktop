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
        self.dienst.tokens.add("t")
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
            return self.dienst.bearbeite(methode, pfad, {"Authorization": "Bearer t"},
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

    def test_veralteter_stand_wird_abgelehnt(self):
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        person["change"] = person["change"] - 1
        status, _, _ = self.anfrage("PUT", f"/api/people/{self.person.handle}", person)
        self.assertEqual(status, 409)
        self.assertEqual(self.v.liste, [])

    def test_nicht_erlaubte_aenderung_abgelehnt(self):
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        person["gender"] = Person.FEMALE if person["gender"] != Person.FEMALE else Person.MALE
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

    def test_zweites_setzen_auf_wartenden_datensatz_abgelehnt(self):
        vmod.ERLAUBT["Person"] = {"gender": {"setzen"}, "event_ref_list": {"anhaengen"}}
        self.ereignis_vorschlagen("e1")
        _, person, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        person["gender"] = Person.UNKNOWN if person["gender"] != Person.UNKNOWN else Person.MALE
        status, _, _ = self.anfrage("PUT", f"/api/people/{self.person.handle}", person)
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
