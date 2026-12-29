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
Tests for stage 2: new people, families and places as proposals, changes to families, withdrawal by gwAnd.
The requests have the form gwAnd sends (core/…/daten/Bearbeiten.kt and Schreibhilfe.kt).

Run: GRAMPSHOME=<folder with test tree> MA_BAUM=<tree name> python3 -m unittest tests/test_familien.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gramps.gen.db import DbTxn  # noqa: E402
from gramps.gen.lib import ChildRef, EventType  # noqa: E402
from gramps.gen.lib.json_utils import object_to_dict  # noqa: E402

from test_vorschlaege import Grundlage, ohne_change  # noqa: E402
from vorschlaege import OFFEN_FRIST, Abgelehnt, Vorschlaege  # noqa: E402
from webapi import Fehler  # noqa: E402


def person(handle, vorname="Max", nachname="Neumann", geschlecht=1):
    return {"_class": "Person", "handle": handle, "gender": geschlecht,
            "primary_name": {"_class": "Name", "type": "Birth Name", "first_name": vorname, "call": "",
                             "surname_list": [{"_class": "Surname", "surname": nachname, "primary": True}]}}


def familie(handle, vater=None, mutter=None, kinder=()):
    return {"_class": "Family", "handle": handle, "father_handle": vater, "mother_handle": mutter, "type": "Married",
            "child_ref_list": [kindverweis(k) for k in kinder]}


def kindverweis(kind):
    return {"_class": "ChildRef", "ref": kind, "frel": "Birth", "mrel": "Birth"}


class FamilienTest(Grundlage):
    def setUp(self):
        super().setUp()
        self.fam = next(f for f in self.db.iter_families()
                        if f.get_father_handle() and f.get_mother_handle() and len(f.get_child_ref_list()) >= 2)
        mitglieder = {self.fam.get_father_handle(), self.fam.get_mother_handle()} | {
            c.ref for c in self.fam.get_child_ref_list()}
        self.fremd = next(p for p in self.db.iter_people() if p.handle not in mitglieder)

    # Hilfen
    def p(self, handle):
        return self.db.get_person_from_handle(handle)

    def f(self, handle=None):
        return self.db.get_family_from_handle(handle or self.fam.handle)

    def stand(self, *handles):
        return {h: ohne_change(object_to_dict(self.p(h) if self.db.has_person_handle(h) else self.f(h))) for h in handles}

    def familie_put(self, aendern, handle=None):
        _, fam, _ = self.anfrage("GET", f"/api/families/{handle or self.fam.handle}")
        aendern(fam)
        return self.anfrage("PUT", f"/api/families/{handle or self.fam.handle}", fam)

    def uebernehmen(self):
        self.assertEqual(len(self.v.liste), 1, [Vorschlaege.zeilen(v) for v in self.v.liste])
        vid = self.v.liste[0]["id"]
        self.v.uebernehmen(self.db, vid)
        return vid

    # ── Neue Personen ───────────────────────────────────────────────────
    def test_neue_person_ohne_verwandtschaft(self):
        status, antwort, _ = self.anfrage("POST", "/api/objects/", [person("a1")])
        self.assertEqual((status, antwort[0]["handle"], antwort[0]["_class"]), (201, "a1", "Person"))
        self.assertFalse(self.db.has_person_handle("a1"))
        self.assertIn("Neumann, Max", " ".join(Vorschlaege.zeilen(self.v.liste[0])))
        vid = self.uebernehmen()
        neu = self.p("a1")
        self.assertEqual((neu.get_primary_name().get_first_name(), neu.get_gender()), ("Max", 1))
        self.assertTrue(neu.gramps_id)
        self.v.zurueckholen(self.db, vid)
        self.assertFalse(self.db.has_person_handle("a1"))

    def test_neue_person_mit_geburt(self):
        neu = person("a1")
        neu["event_ref_list"] = [{"_class": "EventRef", "ref": "b1", "role": "Primary"}]
        neu["birth_ref_index"] = 0
        status, a, _ = self.anfrage("POST", "/api/objects/", [self.neues_ereignis("b1", typ="Birth", jahr=1901), neu])
        self.assertEqual(status, 201, a)
        self.assertIn("1901", " ".join(Vorschlaege.zeilen(self.v.liste[0])))
        self.uebernehmen()
        geburt = self.p("a1").get_birth_ref()
        self.assertEqual(geburt.ref, "b1")
        self.assertEqual(self.db.get_event_from_handle("b1").get_date_object().get_year(), 1901)

    def test_handle_schon_vergeben(self):
        self.assertEqual(self.anfrage("POST", "/api/objects/", [person(self.fremd.handle)])[0], 409)
        self.anfrage("POST", "/api/objects/", [person("a1")])
        self.assertEqual(self.anfrage("POST", "/api/objects/", [person("a1")])[0], 409)
        self.assertEqual(len(self.v.liste), 1)

    def test_anderes_wird_abgelehnt(self):
        status, _, _ = self.anfrage("POST", "/api/objects/", [{"_class": "Citation", "handle": "c1", "page": "1"}])
        self.assertEqual(status, 422)
        self.assertEqual(self.v.liste, [])

    # ── Neue Familien ───────────────────────────────────────────────────
    def test_partner(self):
        """gwAnd: ein POST mit neuer Person und neuer Familie."""
        vorher = self.stand(self.fremd.handle)
        status, a, _ = self.anfrage("POST", "/api/objects/",
                                    [person("a1", "Eva", geschlecht=0), familie("f1", vater=self.fremd.handle, mutter="a1")])
        self.assertEqual(status, 201, a)
        self.assertFalse(self.db.has_family_handle("f1"))
        vid = self.uebernehmen()
        neu = self.f("f1")
        self.assertEqual((neu.get_father_handle(), neu.get_mother_handle()), (self.fremd.handle, "a1"))
        self.assertEqual(neu.get_relationship().xml_str(), "Married")
        self.assertIn("f1", self.p(self.fremd.handle).get_family_handle_list())
        self.assertEqual(self.p("a1").get_family_handle_list(), ["f1"])
        eintrag = self.v.protokoll_eintraege(vid)[-1]
        self.assertIn(self.fremd.handle, [o["handle"] for o in eintrag["objekte"]])  # mitgeänderte Person
        self.v.zurueckholen(self.db, vid)
        self.assertFalse(self.db.has_family_handle("f1"))
        self.assertFalse(self.db.has_person_handle("a1"))
        self.assertEqual(self.stand(self.fremd.handle), vorher)

    def test_partner_rueckgaengig_in_gramps(self):
        vorher = self.stand(self.fremd.handle)
        self.anfrage("POST", "/api/objects/", [person("a1"), familie("f1", vater="a1", mutter=self.fremd.handle)])
        self.uebernehmen()
        self.db.undo()
        self.assertFalse(self.db.has_family_handle("f1"))
        self.assertFalse(self.db.has_person_handle("a1"))
        self.assertEqual(self.stand(self.fremd.handle), vorher)

    def test_neue_familie_mit_eltern_fuer_vorhandene_person(self):
        """gwAnd, Vater ohne freie Elternfamilie: POST mit neuer Person und neuer Familie, Kind ist die vorhandene."""
        self.anfrage("POST", "/api/objects/", [person("a1"), familie("f1", vater="a1", kinder=[self.fremd.handle])])
        self.uebernehmen()
        self.assertIn("f1", self.p(self.fremd.handle).get_parent_family_handle_list())
        self.assertEqual([c.ref for c in self.f("f1").get_child_ref_list()], [self.fremd.handle])

    def test_familie_mit_unbekannter_person(self):
        status, _, _ = self.anfrage("POST", "/api/objects/", [familie("f1", vater="gibtesnicht")])
        self.assertEqual(status, 422)
        self.assertEqual(self.v.liste, [])

    # ── Änderungen an Familien ──────────────────────────────────────────
    def test_neues_kind_in_zwei_schritten(self):
        """gwAnd: POST mit neuer Person, dann PUT der Familie; das ergibt EINEN Vorschlag."""
        self.anfrage("POST", "/api/objects/", [person("a1")])
        self.assertEqual(len(self.v.liste), 1)
        status, a, _ = self.familie_put(lambda f: f["child_ref_list"].append(kindverweis("a1")))
        self.assertEqual(status, 200, a)
        self.assertEqual(len(self.v.liste), 1)
        zeilen = " | ".join(Vorschlaege.zeilen(self.v.liste[0]))
        self.assertIn("Neumann, Max", zeilen)
        kinder = [c.ref for c in self.fam.get_child_ref_list()]
        vorher = self.stand(self.fam.handle, *kinder)
        vid = self.uebernehmen()
        self.assertEqual([c.ref for c in self.f().get_child_ref_list()], kinder + ["a1"])
        self.assertEqual(self.p("a1").get_parent_family_handle_list(), [self.fam.handle])
        self.assertEqual({h: s for h, s in self.stand(*kinder).items()}, {h: vorher[h] for h in kinder})
        self.v.zurueckholen(self.db, vid)
        self.assertFalse(self.db.has_person_handle("a1"))
        self.assertEqual(self.stand(self.fam.handle, *kinder), vorher)

    def test_vorhandene_person_als_kind(self):
        status, a, _ = self.familie_put(lambda f: f["child_ref_list"].append(kindverweis(self.fremd.handle)))
        self.assertEqual(status, 200, a)
        self.uebernehmen()
        self.assertIn(self.fam.handle, self.p(self.fremd.handle).get_parent_family_handle_list())
        ref = self.f().get_child_ref_list()[-1]
        self.assertEqual((ref.ref, ref.get_father_relation().xml_str()), (self.fremd.handle, "Birth"))

    def test_kind_schon_in_der_familie(self):
        kind = self.fam.get_child_ref_list()[0].ref
        status, _, _ = self.familie_put(lambda f: f["child_ref_list"].append(kindverweis(kind)))
        self.assertEqual(status, 422)

    def test_kind_loesen(self):
        kinder = [c.ref for c in self.fam.get_child_ref_list()]
        vorher = self.stand(self.fam.handle, *kinder)
        status, a, _ = self.familie_put(lambda f: f["child_ref_list"].pop(0))
        self.assertEqual(status, 200, a)
        self.assertEqual(self.stand(self.fam.handle, *kinder), vorher)  # noch nichts geschrieben
        vid = self.uebernehmen()
        self.assertEqual([c.ref for c in self.f().get_child_ref_list()], kinder[1:])
        self.assertNotIn(self.fam.handle, self.p(kinder[0]).get_parent_family_handle_list())
        self.assertTrue(self.db.has_person_handle(kinder[0]))  # die Person bleibt
        self.v.zurueckholen(self.db, vid)
        self.assertEqual(self.stand(self.fam.handle, *kinder), vorher)

    def test_kind_verschieben(self):
        kinder = [c.ref for c in self.fam.get_child_ref_list()]
        vorher = self.stand(*kinder)

        def tauschen(f):
            f["child_ref_list"][0], f["child_ref_list"][1] = f["child_ref_list"][1], f["child_ref_list"][0]
        self.assertEqual(self.familie_put(tauschen)[0], 200)
        self.uebernehmen()
        self.assertEqual([c.ref for c in self.f().get_child_ref_list()][:2], [kinder[1], kinder[0]])
        self.assertEqual(self.stand(*kinder), vorher)

    def test_kindverweis_veraendern_abgelehnt(self):
        status, _, _ = self.familie_put(lambda f: f["child_ref_list"][0].__setitem__("frel", "Adopted"))
        self.assertEqual(status, 422)

    def test_elternteil_loesen_und_eintragen(self):
        vater = self.fam.get_father_handle()
        vorher = self.stand(self.fam.handle, vater)
        self.assertEqual(self.familie_put(lambda f: f.__setitem__("father_handle", None))[0], 200)
        self.uebernehmen()
        self.assertIsNone(self.f().get_father_handle())
        self.assertNotIn(self.fam.handle, self.p(vater).get_family_handle_list())
        self.assertEqual(self.familie_put(lambda f: f.__setitem__("father_handle", vater))[0], 200)
        self.uebernehmen()
        self.assertEqual(self.f().get_father_handle(), vater)
        self.assertEqual(self.stand(self.fam.handle, vater), vorher)

    def test_elternteil_ersetzen_abgelehnt(self):
        status, _, _ = self.familie_put(lambda f: f.__setitem__("father_handle", self.fremd.handle))
        self.assertEqual(status, 422)

    def test_anderes_feld_der_familie_abgelehnt(self):
        status, _, _ = self.familie_put(lambda f: f.__setitem__("type", "Unmarried"))
        self.assertEqual(status, 422)

    def test_familienereignis(self):
        self.anfrage("POST", "/api/objects/", [self.neues_ereignis("h1", typ="Marriage", jahr=1880)])
        status, a, _ = self.familie_put(
            lambda f: f["event_ref_list"].append({"_class": "EventRef", "ref": "h1", "role": "Family"}))
        self.assertEqual(status, 200, a)
        self.assertIn("1880", " ".join(Vorschlaege.zeilen(self.v.liste[0])))
        self.uebernehmen()
        ref = self.f().get_event_ref_list()[-1]
        self.assertEqual((ref.ref, ref.get_role().xml_str()), ("h1", "Family"))
        self.assertEqual(self.db.get_event_from_handle("h1").get_type(), EventType.MARRIAGE)

    # ── Konflikt und Sperre ─────────────────────────────────────────────
    def test_kinderliste_in_gramps_geaendert(self):
        self.familie_put(lambda f: f["child_ref_list"].pop(0))
        with DbTxn("anderswo", self.db) as trans:
            fam = self.f()
            ref = ChildRef()
            ref.ref = self.fremd.handle
            fam.add_child_ref(ref)
            self.db.commit_family(fam, trans)
        vorher = self.stand(self.fam.handle)
        with self.assertRaises(Abgelehnt):
            self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        self.assertEqual(self.stand(self.fam.handle), vorher)

    def test_platz_inzwischen_besetzt(self):
        vater = self.fam.get_father_handle()
        with DbTxn("ohne Vater", self.db) as trans:
            fam = self.f()
            fam.set_father_handle(None)
            self.db.commit_family(fam, trans)
        self.assertEqual(self.familie_put(lambda f: f.__setitem__("father_handle", self.fremd.handle))[0], 200)
        with DbTxn("anderswo", self.db) as trans:
            fam = self.f()
            fam.set_father_handle(vater)
            self.db.commit_family(fam, trans)
        with self.assertRaises(Abgelehnt):
            self.v.uebernehmen(self.db, self.v.liste[0]["id"])
        self.assertEqual(self.f().get_father_handle(), vater)

    def test_veralteter_stand_der_familie(self):
        status, _, _ = self.familie_put(lambda f: f.__setitem__("change", f["change"] - 1))
        self.assertEqual(status, 409)

    def test_zweiter_vorschlag_gleiche_kinderliste(self):
        self.familie_put(lambda f: f["child_ref_list"].pop(0))
        self.assertEqual(self.familie_put(lambda f: f["child_ref_list"].pop(1))[0], 409)

    def test_offenes_fenster_eines_beteiligten_sperrt(self):
        self.familie_put(lambda f: f["child_ref_list"].append(kindverweis(self.fremd.handle)))
        vorher = self.stand(self.fam.handle, self.fremd.handle)
        for offen in (self.fremd.handle, self.fam.handle):
            self.v.editor_offen = lambda h, offen=offen: h == offen
            with self.assertRaises(Abgelehnt):
                self.v.uebernehmen(self.db, self.v.liste[0]["id"])
            self.assertEqual(self.stand(self.fam.handle, self.fremd.handle), vorher)
        self.v.editor_offen = None
        vid = self.uebernehmen()
        self.v.editor_offen = lambda h: h == self.fremd.handle
        with self.assertRaises(Abgelehnt):
            self.v.zurueckholen(self.db, vid)

    def test_zurueckholen_verweigert_wenn_beteiligte_person_geaendert(self):
        self.familie_put(lambda f: f["child_ref_list"].append(kindverweis(self.fremd.handle)))
        vid = self.uebernehmen()
        with DbTxn("anderswo", self.db) as trans:
            p = self.p(self.fremd.handle)
            p.set_privacy(not p.get_privacy())
            self.db.commit_person(p, trans)
        with self.assertRaises(Abgelehnt):
            self.v.zurueckholen(self.db, vid)
        self.assertIn(self.fremd.handle, [c.ref for c in self.f().get_child_ref_list()])

    # ── Rücknahme durch gwAnd ───────────────────────────────────────────
    def test_ruecknahme_nach_gescheitertem_zweiten_schritt(self):
        """gwAnd (mitRuecknahme): scheitert das PUT, folgt DELETE für die neuen Objekte."""
        self.anfrage("POST", "/api/objects/", [self.neues_ereignis("b1", typ="Birth"), person("a1")])
        self.assertEqual(len(self.v.liste), 1)
        self.assertEqual(self.anfrage("DELETE", "/api/people/a1")[0], 200)
        self.assertEqual(self.anfrage("DELETE", "/api/events/b1")[0], 200)
        self.assertEqual(self.v.liste, [])
        self.assertEqual(self.v.verlauf[-1]["status"], "zurueckgenommen")

    def test_wartendes_ereignis_wird_zurueckgenommen(self):
        self.anfrage("POST", "/api/objects/", [self.neues_ereignis("e1")])
        self.assertIn("e1", self.v.offen_objekte)
        self.assertEqual(self.anfrage("DELETE", "/api/events/e1")[0], 200)
        self.assertEqual(self.v.offen_objekte, {})

    def test_am_baum_wird_nichts_geloescht(self):
        self.assertEqual(self.anfrage("DELETE", f"/api/people/{self.fremd.handle}")[0], 422)
        self.assertTrue(self.db.has_person_handle(self.fremd.handle))
        self.anfrage("POST", "/api/objects/", [person("a1")])
        self.uebernehmen()
        self.assertEqual(self.anfrage("DELETE", "/api/people/a1")[0], 422)  # übernommen: gehört jetzt zum Baum
        self.assertTrue(self.db.has_person_handle("a1"))

    # ── Neue Orte ───────────────────────────────────────────────────────
    def ort(self, handle="c1", name="Neudorf"):
        return {"_class": "Place", "handle": handle, "title": name, "name": {"_class": "PlaceName", "value": name},
                "place_type": "Unknown"}

    def ereignis_am_ort(self, handle, ort):
        ev = self.neues_ereignis(handle)
        ev["place"] = ort
        self.anfrage("POST", "/api/objects/", [ev])
        _, p, _ = self.anfrage("GET", f"/api/people/{self.person.handle}")
        p["event_ref_list"].append({"_class": "EventRef", "ref": handle, "role": "Primary"})
        return self.anfrage("PUT", f"/api/people/{self.person.handle}", p)

    def test_neuer_ort_mit_ereignis(self):
        self.assertEqual(self.anfrage("POST", "/api/objects/", [self.ort()])[0], 201)
        self.assertEqual(self.v.liste, [])  # der Ort allein ist noch kein Vorschlag
        status, a, _ = self.ereignis_am_ort("e1", "c1")
        self.assertEqual(status, 200, a)
        self.assertIn("Neudorf", " ".join(Vorschlaege.zeilen(self.v.liste[0])))
        vid = self.uebernehmen()
        ort = self.db.get_place_from_handle("c1")
        self.assertEqual(ort.get_name().get_value(), "Neudorf")
        self.assertEqual(self.db.get_event_from_handle("e1").get_place_handle(), "c1")
        self.v.zurueckholen(self.db, vid)
        self.assertFalse(self.db.has_place_handle("c1"))
        self.assertFalse(self.db.has_event_handle("e1"))

    def test_unbenutzter_ort_verfaellt(self):
        uhr = [1000.0]
        self.v.jetzt = lambda: uhr[0]
        self.anfrage("POST", "/api/objects/", [self.ort()])
        uhr[0] += OFFEN_FRIST + 1
        self.assertEqual(self.ereignis_am_ort("e1", "c1")[0], 422)
        self.assertEqual(self.v.liste, [])

    # ── Für gwAnd: was wartet ───────────────────────────────────────────
    def test_wartende_vorschlaege(self):
        self.assertEqual(self.anfrage("GET", "/api/desktop/proposals/")[1], [])
        self.anfrage("POST", "/api/objects/", [person("a1")])
        self.familie_put(lambda f: f["child_ref_list"].append(kindverweis("a1")))
        status, liste, _ = self.anfrage("GET", "/api/desktop/proposals/")
        self.assertEqual((status, len(liste)), (200, 1))
        w = liste[0]
        self.assertEqual(w["new_people"], [{"handle": "a1", "name": "Neumann, Max", "family": self.fam.handle,
                                            "family_new": False, "role": "child"}])
        self.assertEqual(w["families"], [self.fam.handle])
        self.assertTrue(w["lines"] and w["id"] and w["time"])
        self.uebernehmen()
        self.assertEqual(self.anfrage("GET", "/api/desktop/proposals/")[1], [])
        self.assertIn("proposals", self.anfrage("GET", "/api/metadata/")[1]["server"]["features"])

    def test_platz_der_neuen_person(self):
        self.anfrage("POST", "/api/objects/", [person("a0")])
        self.anfrage("POST", "/api/objects/", [person("a1"), familie("f1", vater=self.fremd.handle, mutter="a1")])
        allein, partner = (w["new_people"][0] for w in self.anfrage("GET", "/api/desktop/proposals/")[1])
        self.assertEqual(allein, {"handle": "a0", "name": "Neumann, Max"})
        self.assertEqual((partner["family"], partner["family_new"], partner["role"]), ("f1", True, "mother"))

    def test_ereignis_nennt_seine_person(self):
        """Auch Vorschläge der Stufe 1 stehen in der Liste, mit der Person, die sie betreffen."""
        h = next(r.ref for r in self.frisch().get_event_ref_list()
                 if len(list(self.db.find_backlink_handles(r.ref))) == 1)
        _, ev, _ = self.anfrage("GET", f"/api/events/{h}")
        ev["description"] = "neu"
        self.anfrage("PUT", f"/api/events/{h}", ev)
        self.assertEqual(self.anfrage("GET", "/api/desktop/proposals/")[1][0]["people"], [self.person.handle])

    def test_betroffene_personen(self):
        kind = self.fam.get_child_ref_list()[0].ref
        self.familie_put(lambda f: f["child_ref_list"].pop(0))
        self.assertEqual(self.anfrage("GET", "/api/desktop/proposals/")[1][0]["people"], [kind])

    # ── Fehlerhafte Anfragen ────────────────────────────────────────────
    def roh(self, methode, pfad, rumpf=b""):
        try:
            return self.dienst.bearbeite(methode, pfad, {"Authorization": f"Bearer {self.token}"}, rumpf)[0]
        except Fehler as e:
            return e.status

    def test_fehlerhafte_anfragen_sind_400(self):
        self.assertEqual(self.roh("POST", "/api/objects/", b"{kaputt"), 400)
        self.assertEqual(self.roh("PUT", f"/api/families/{self.fam.handle}", b"[1,"), 400)
        self.assertEqual(self.roh("GET", "/api/people/?page=x"), 400)
        self.assertEqual(self.roh("GET", "/api/families/?pagesize=-3"), 400)
        self.assertEqual(self.roh("GET", "/api/families/?rules=%7B"), 400)
        self.assertEqual(self.roh("POST", "/api/token/", b"[]"), 400)
        self.assertEqual(self.roh("POST", "/api/objects/", b'{"_class": "Person"}'), 422)


if __name__ == "__main__":
    unittest.main()
