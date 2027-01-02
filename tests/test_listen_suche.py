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
"""Lists of events, families and notes with filters, their pages, and the search over everything (gwAnd 1.8).

Run: GRAMPSHOME=<folder with a tree> MA_BAUM=<name> python3 -m unittest tests/test_listen_suche.py
The comparison with Gramps Web needs, like tests/test_nachschlagen.py, a local tree that is an export of the tree on
the server, and MA_WEB_URL, MA_WEB_USER, MA_WEB_PASSFILE. It only reads on the server.

Known differences, left out of the comparison: the time between two dates is written by Gramps Desktop ("1 Tag",
"um 0 Tage", "(10 Tage)") where Gramps Web writes "1 Tage", "0 Tage", "10 Tage"; a missing parent is null here and ""
there; the order of the objects that refer to an object is that of each database; the order of hits of the search is
close, not equal (the number and the set of hits are compared).
"""
import json
import os
import re
import sys
import unittest
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_vorschlaege import Grundlage  # noqa: E402
from test_nachschlagen import URL, Web  # noqa: E402
from webapi import Fehler  # noqa: E402
import suche  # noqa: E402

ALLE = ",".join(suche.ARTEN)
EK = "handle,gramps_id,type,description,place,private,change,profile,extended"
EREIGNISSE = dict(locale="de", profile="participants", keys=EK, extend="tag_list")
FAMILIEN = dict(locale="de", profile="self", keys="handle,gramps_id,private,change,profile,extended", extend="tag_list")
NOTIZEN = dict(locale="de", keys="handle,gramps_id,type,text,private,change,extended", extend="tag_list")


def regeln(*paare, **mehr):
    return json.dumps(dict({"function": "and", "rules": [{"name": n, "values": w} for n, w in paare]}, **mehr))


class Lokal(Grundlage):
    def frage(self, pfad, **q):
        """-> (status, answer, total); an error of the service as its status and message."""
        try:
            status, antwort, kopf = self.dienst.bearbeite("GET", pfad + ("?" + urlencode(q) if q else ""),
                                                          {"Authorization": f"Bearer {self.token}"}, b"")
            return status, antwort, kopf.get("X-Total-Count")
        except Fehler as e:
            return e.status, e.text, None

    def treffer(self, query, **q):
        status, antwort, gesamt = self.frage("/api/search/", query=query, **q)
        self.assertEqual(status, 200, antwort)
        return [(t["object_type"], t["object"]["gramps_id"]) for t in antwort], int(gesamt)


class ListenTest(Lokal):
    def test_ereignisse_sortiert_und_geblaettert(self):
        _, erste, gesamt = self.frage("/api/events/", page=1, pagesize=25, sort="-date", **EREIGNISSE)
        _, zweite, _ = self.frage("/api/events/", page=2, pagesize=25, sort="-date", **EREIGNISSE)
        self.assertEqual(int(gesamt), self.db.get_number_of_events())
        self.assertEqual((len(erste), len(zweite)), (25, 25))
        self.assertFalse({e["handle"] for e in erste} & {e["handle"] for e in zweite})
        werte = [self.db.get_event_from_handle(e["handle"]).get_date_object().get_sort_value() for e in erste + zweite]
        self.assertEqual(werte, sorted(werte, reverse=True))
        self.assertEqual(set(erste[0]), set(EK.split(",")))
        self.assertEqual(set(erste[0]["profile"]), {"date", "place", "place_name", "summary", "type", "participants"})
        self.assertEqual(erste[0]["extended"], {"tags": []})

    def test_teilnehmer_und_sprache(self):
        ref = self.person.get_birth_ref() or self.person.get_event_ref_list()[0]
        for sprache, geburt in (("de", "Geburt"), ("en", "Birth")):
            _, e, _ = self.frage(f"/api/events/{ref.ref}", profile="all", extend="all", locale=sprache)
            leute = e["profile"]["participants"]["people"]
            self.assertIn(self.person.handle, [p["person"]["handle"] for p in leute])
            self.assertEqual(set(e["extended"]), {"citations", "media", "notes", "place", "tags"})
            if self.person.get_birth_ref():
                self.assertEqual(e["profile"]["type"], geburt)
                self.assertTrue(e["profile"]["summary"].startswith(geburt + " - "))
                self.assertIn("citations", e["profile"])

    def test_filter_sind_die_regeln_von_gramps(self):
        from gramps.gen.lib import EventType
        geburten = [e for e in self.db.iter_events() if e.get_type() == EventType.BIRTH]
        _, liste, gesamt = self.frage("/api/events/", sort="date", rules=regeln(("HasType", ["Birth"])), **EREIGNISSE)
        self.assertEqual((int(gesamt), len(liste)), (len(geburten), len(geburten)))
        alt = [e for e in geburten if e.get_date_object().is_valid() and 1800 <= e.get_date_object().get_year() <= 1850]
        _, liste, gesamt = self.frage("/api/events/", sort="date", **EREIGNISSE, rules=regeln(
            ("HasType", ["Birth"]), ("HasData", ["", "between 1800 and 1850", "", ""])))
        self.assertGreater(len(alt), 0)
        gefunden = {e["handle"] for e in liste}  # the date is read in English, whatever language Gramps runs in
        self.assertLessEqual({e.handle for e in alt}, gefunden)
        from gramps.gen.lib import Date
        for h in gefunden - {e.handle for e in alt}:  # Gramps also matches dates like "about 1799"
            self.assertNotEqual(self.db.get_event_from_handle(h).get_date_object().get_modifier(), Date.MOD_NONE)
        self.assertLess(len(gefunden), len(geburten))
        _, liste, _ = self.frage("/api/events/", sort="date", rules=regeln(("HasType", ["Birth"]), invert=True), **EREIGNISSE)
        self.assertEqual(len(liste), self.db.get_number_of_events() - len(geburten))
        text = next(n.get() for n in self.db.iter_notes() if len(n.get()) > 12)[3:10]
        _, liste, _ = self.frage("/api/notes/", sort="gramps_id", rules=regeln(("MatchesRegexpOf", [text])), **NOTIZEN)
        self.assertEqual({n["handle"] for n in liste},
                         {n.handle for n in self.db.iter_notes() if text.lower() in n.get().lower()})

    def test_familien_und_notizen(self):
        _, liste, gesamt = self.frage("/api/families/", page=1, pagesize=40, sort="surname", **FAMILIEN)
        self.assertEqual(int(gesamt), self.db.get_number_of_families())
        namen = [f["profile"]["family_surname"] for f in liste]
        self.assertEqual([n.lower()[:3] for n in namen], sorted(n.lower()[:3] for n in namen))
        _, liste, _ = self.frage("/api/families/", sort="surname", rules=regeln(("HasRelType", ["Married"])), **FAMILIEN)
        self.assertTrue(liste and all(f["profile"]["relationship"] == "Verheiratet" for f in liste))
        _, liste, _ = self.frage("/api/notes/", page=1, pagesize=30, **NOTIZEN)  # without "sort": by Gramps ID
        self.assertEqual([n["gramps_id"] for n in liste], sorted(n["gramps_id"] for n in liste))
        fam = next(f for f in self.db.iter_families() if f.get_child_ref_list() and f.get_event_ref_list())
        _, f, _ = self.frage(f"/api/families/{fam.handle}", profile="all", extend="all", locale="de")
        self.assertEqual(len(f["profile"]["children"]), len(fam.get_child_ref_list()))
        self.assertEqual(len(f["profile"]["events"]), len(fam.get_event_ref_list()))
        self.assertIn("person", f["profile"]["references"])
        self.assertEqual(set(f["extended"]), {"children", "citations", "events", "father", "media", "mother", "notes",
                                              "tags"})

    def test_schlagworte_und_arten(self):
        status, vorher, _ = self.frage("/api/tags/")
        self.assertEqual((status, len(vorher)), (200, self.db.get_number_of_tags()))
        from gramps.gen.lib import Tag
        from gramps.gen.db import DbTxn
        with DbTxn("Tag", self.db) as trans:
            tag = Tag()
            tag.set_name("Zzprobe")
            self.db.add_tag(tag, trans)
        self.assertEqual(sorted(t["name"] for t in self.frage("/api/tags/")[1]),
                         sorted([t["name"] for t in vorher] + ["Zzprobe"]))
        self.assertEqual(self.frage("/api/types/default/family_relation_types")[1],
                         ["Married", "Unmarried", "Civil Union", "Unknown"])
        self.assertIn("Source text", self.frage("/api/types/default/note_types")[1])
        self.assertIn("Birth", self.frage("/api/types/default/event_types")[1])
        self.assertEqual(self.frage("/api/types/default/quatsch")[0], 404)

    def test_fehler(self):
        for q, status in ((dict(rules=regeln(("GibtEsNicht", ["x"]))), 404), (dict(rules='{"function":"and"'), 400),
                          (dict(rules=regeln(("HasData", ["x"]))), 422), (dict(sort="quatsch"), 422),
                          (dict(page="x"), 400)):
            self.assertEqual(self.frage("/api/events/", **dict(dict(sort="-date"), **q), **EREIGNISSE)[0], status, q)
        self.assertEqual(self.frage("/api/events/abcdef", profile="all", extend="all")[0], 404)

    def test_alte_anfragen_bleiben(self):
        """What gwAnd up to 1.7 asks keeps its answer: anniversaries, and an event without extras."""
        status, liste, _ = self.frage("/api/events/", dates="*/3/*", profile="all", locale="de")
        self.assertEqual(status, 200)
        self.assertTrue(all("references" in e["profile"] for e in liste))
        ref = self.person.get_event_ref_list()[0]
        self.assertNotIn("profile", self.frage(f"/api/events/{ref.ref}")[1])


class SucheTest(Lokal):
    def test_name_findet_person_zuerst(self):
        name = self.person.get_primary_name()
        vor, nach = name.get_first_name().split()[0], name.get_surname()
        treffer, gesamt = self.treffer(f"{vor} {nach}", type=ALLE)
        self.assertEqual(treffer[0][0], "person")
        self.assertIn(("person", self.person.gramps_id), treffer)
        self.assertEqual(self.treffer(f"{nach} {vor}", type=ALLE)[1], gesamt)  # every word, in any order
        self.assertEqual(self.treffer(f"{nach.upper()}, {vor.lower()}", type=ALLE)[1], gesamt)
        self.assertGreater(self.treffer(f"{vor} OR {nach}", type=ALLE)[1], gesamt)
        self.assertEqual(self.treffer(f"{vor} gibtesnichtxyz", type=ALLE)[1], 0)

    def test_wortanfang_und_umlaute(self):
        self.assertEqual(self.treffer("lüne")[1], 0)  # a whole word, unless it ends in *
        mit, ohne = self.treffer("lüne*")[1], self.treffer("lune*")[1]
        self.assertGreater(mit, 0)
        self.assertEqual(mit, ohne)
        self.assertEqual(self.treffer("LÜNE*")[1], mit)

    def test_was_gefunden_wird(self):
        self.assertEqual(self.treffer(self.person.gramps_id, type="person")[0], [("person", self.person.gramps_id)])
        self.assertEqual(self.treffer(self.person.handle)[1], 0)  # handles are not words
        from gramps.gen.lib import EventType
        geburten = sum(1 for e in self.db.iter_events() if e.get_type() == EventType.BIRTH)
        self.assertEqual(self.treffer("birth", type="event")[1], geburten)  # kinds by their English name
        self.assertEqual(self.treffer("birth", type="person")[1], 0)
        notiz = next(n for n in self.db.iter_notes() if re.search(r"\w{9,}", n.get()))
        wort = re.search(r"\w{9,}", notiz.get()).group(0)
        self.assertIn(("note", notiz.gramps_id), self.treffer(wort, type="note", pagesize=200)[0])

    def test_blaettern_und_arten(self):
        alle, gesamt = self.treffer("a*", type=ALLE, pagesize=10)
        zweite, _ = self.treffer("a*", type=ALLE, pagesize=10, page=2)
        self.assertEqual((len(alle), len(zweite)), (10, 10))
        self.assertFalse(set(alle) & set(zweite))
        nur_orte, orte = self.treffer("a*", type="place", pagesize=200)
        self.assertTrue(0 < orte < gesamt)
        self.assertEqual({a for a, _ in nur_orte}, {"place"})
        self.assertEqual(self.frage("/api/search/", query="a*", type="quatsch")[0], 422)
        self.assertEqual(self.frage("/api/search/", query="")[0], 422)
        self.assertEqual(self.treffer("( ) ,")[1], 0)

    def test_profil_fuer_die_anzeige(self):
        _, antwort, _ = self.frage("/api/search/", query=self.person.gramps_id, type="person", profile="all", locale="de")
        profil = antwort[0]["object"]["profile"]
        self.assertEqual(profil["handle"], self.person.handle)
        self.assertEqual(len(profil["events"]), len(self.person.get_event_ref_list()))
        self.assertEqual(set(antwort[0]), {"handle", "object", "object_type", "rank", "score"})
        _, antwort, _ = self.frage("/api/search/", query=self.person.gramps_id, type="person")
        self.assertNotIn("profile", antwort[0]["object"])

    def test_index_folgt_dem_baum(self):
        from gramps.gen.db import DbTxn
        from gramps.gen.lib import Note
        self.assertEqual(self.treffer("Zzzprobewort")[1], 0)
        with DbTxn("Notiz", self.db) as trans:
            notiz = Note("Hier steht Zzzprobewort.")
            self.db.add_note(notiz, trans)
        self.assertEqual(self.treffer("Zzzprobewort")[1], 0)  # the index is as old as its last build
        self.dienst.suchindex.veraltet = True  # the Gramplet sets this on every change of the tree
        self.assertEqual(self.treffer("Zzzprobewort")[0], [("note", notiz.gramps_id)])

    def test_merkmale(self):
        features = self.frage("/api/metadata/")[1]["server"]["features"]
        self.assertIn("search", features)
        self.assertIn("lists", features)


DIAGRAMM = dict(profile="self", extend="primary_parent_family,family_list,parent_family_list",
                keys="handle,gramps_id,profile,extended")


def oder(*paare):
    return regeln(*paare, function="or")


class VerbindungTest(Lokal):
    """What gwAnd asks for its relationship chart (server feature "connections")."""

    def umkreis(self, gramps_id, schritte):
        status, liste, gesamt = self.frage("/api/people/", rules=oder(("DegreesOfSeparation", [gramps_id, schritte])),
                                           **DIAGRAMM)
        self.assertEqual(status, 200, liste)
        self.assertEqual(int(gesamt), len(liste))
        return liste

    def test_schritte(self):
        from gramps.gen.lib import Family
        ich = self.person
        fam = next(f for f in self.db.iter_families() if f.get_father_handle() and f.get_mother_handle()
                   and len(f.get_child_ref_list()) > 1)
        kind = self.db.get_person_from_handle(fam.get_child_ref_list()[0].ref)
        self.assertEqual([p["handle"] for p in self.umkreis(kind.gramps_id, 0)], [kind.handle])
        eins = {p["handle"] for p in self.umkreis(kind.gramps_id, 1)}
        self.assertLessEqual({fam.get_father_handle(), fam.get_mother_handle()}
                             | {c.ref for c in fam.get_child_ref_list()}, eins)  # parents and siblings
        for fh in kind.get_family_handle_list():  # partners and children
            f = self.db.get_family_from_handle(fh)
            self.assertLessEqual({c.ref for c in f.get_child_ref_list()}, eins)
        zwei = {p["handle"] for p in self.umkreis(kind.gramps_id, 2)}
        self.assertLess(eins, zwei)
        self.assertEqual({p["handle"] for p in self.umkreis(kind.gramps_id, "2")}, zwei)
        self.assertEqual(self.umkreis("I99999", 2), [])
        self.assertEqual(ich.gramps_id, self.umkreis(ich.gramps_id, 0)[0]["gramps_id"])

    def test_form_fuer_das_diagramm(self):
        fam = next(f for f in self.db.iter_families() if f.get_father_handle() and f.get_child_ref_list())
        kind = self.db.get_person_from_handle(fam.get_child_ref_list()[0].ref)
        liste = self.umkreis(kind.gramps_id, 1)
        self.assertEqual([p["gramps_id"] for p in liste], sorted(p["gramps_id"] for p in liste))
        p = next(p for p in liste if p["handle"] == kind.handle)
        self.assertEqual(set(p), {"handle", "gramps_id", "profile", "extended"})
        self.assertEqual(set(p["extended"]), {"primary_parent_family", "families", "parent_families"})
        eltern = p["extended"]["primary_parent_family"]
        self.assertEqual(eltern["handle"], kind.get_parent_family_handle_list()[0])
        self.assertIn("father_handle", eltern)
        self.assertEqual(set(eltern["child_ref_list"][0]) >= {"ref", "frel", "mrel"}, True)
        self.assertEqual(len(p["extended"]["families"]), len(kind.get_family_handle_list()))

    def test_weg_zwischen_zwei_personen(self):
        fam = next(f for f in self.db.iter_families() if f.get_father_handle() and f.get_child_ref_list())
        vater = self.db.get_person_from_handle(fam.get_father_handle())
        kind = self.db.get_person_from_handle(fam.get_child_ref_list()[0].ref)
        status, liste, _ = self.frage("/api/people/", **DIAGRAMM,
                                      rules=oder(("RelationshipPathBetween", [kind.gramps_id, vater.gramps_id])))
        self.assertEqual(status, 200, liste)
        self.assertLessEqual({kind.handle, vater.handle}, {p["handle"] for p in liste})

    def test_fehler_und_merkmal(self):
        for werte in (["I0001"], ["I0001", "x"], ["I0001", 2.5], []):
            self.assertEqual(self.frage("/api/people/", rules=oder(("DegreesOfSeparation", werte)))[0], 422, werte)
        self.assertIn("connections", self.frage("/api/metadata/")[1]["server"]["features"])


_SPANNE = re.compile(r"^(um |about )?\(?(\d+ \w+(, \d+ \w+)*)\)?$")


def gleichbar(x, schluessel=""):
    """Leaves out what is known to differ (see the head of this file)."""
    if isinstance(x, dict):
        aus = {}
        for k, v in x.items():
            if k in ("age", "span") and isinstance(v, str):
                m = _SPANNE.match(v)
                v = re.sub(r"\b1 (Tag|Monat|Jahr)e\b", r"1 \1", m.group(2)) if m else "?"
                v = "?" if v.startswith("0 ") else v
            elif k == "text" and schluessel == "date":
                continue  # the text of a valid date is lost in the export the local tree comes from
            elif k in ("father_handle", "mother_handle"):
                v = v or None
            elif k in ("score", "rank"):
                continue
            aus[k] = gleichbar(v, k)
        return aus
    if isinstance(x, list):
        aus = [gleichbar(v, schluessel) for v in x]
        if schluessel in ("person", "family", "event", "place", "citation", "media") and all(isinstance(v, dict) for v in aus):
            aus.sort(key=lambda v: json.dumps(v, sort_keys=True))  # lists inside "references"
        return aus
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

    def beide(self, pfad, **q):
        sw, w, nw = self.web.anfrage("GET", pfad, q)
        sm, m, nm = self.frage(pfad, **q)
        self.assertEqual(sm, sw, (pfad, q, m if sm != 200 else w))
        if sw == 200:
            if isinstance(w, list):
                self.assertEqual(nm, nw, (pfad, q))
            self.assertEqual(gleichbar(json.loads(json.dumps(m))), gleichbar(w), (pfad, q))
        return w

    def test_listen_sortiert(self):
        for sort in ("-date", "date", "type", "-type", "place", "gramps_id", "-gramps_id", "change", "-change"):
            self.beide("/api/events/", page=2, pagesize=40, sort=sort, **EREIGNISSE)
        for sort in ("surname", "-surname", "gramps_id", "change", "-change"):
            for sprache in ("de", "en"):
                self.beide("/api/families/", page=1, pagesize=155, sort=sort, **dict(FAMILIEN, locale=sprache))
        for sort in ("gramps_id", "-gramps_id", "text", "type", "change", "-change"):
            self.beide("/api/notes/", page=3, pagesize=40, sort=sort, **NOTIZEN)
        self.beide("/api/events/", page=5, pagesize=60, sort="-date", **dict(EREIGNISSE, locale="en"))
        self.beide("/api/notes/", page=1, pagesize=60, **NOTIZEN)
        self.beide("/api/events/", page=999, pagesize=60, sort="-date", **EREIGNISSE)

    def test_filter(self):
        e, f, n = "/api/events/", "/api/families/", "/api/notes/"
        for pfad, sort, r, form in (
                (e, "-date", regeln(("HasType", ["Birth"])), EREIGNISSE),
                (e, "date", regeln(("HasType", ["Marriage"])), EREIGNISSE),
                (e, "date", regeln(("HasType", ["Militärdienst"])), EREIGNISSE),
                (e, "-date", regeln(("HasData", ["", "between 1800 and 1850", "", ""])), EREIGNISSE),
                (e, "date", regeln(("HasData", ["", "between 1 and 1700", "", ""])), EREIGNISSE),
                (e, "type", regeln(("HasData", ["", "between 1990 and 9999", "", ""])), EREIGNISSE),
                (e, "-date", regeln(("HasData", ["", "", "", "bäcker"])), EREIGNISSE),
                (e, "-date", regeln(("HasData", ["", "", "", "BÄCKER"])), EREIGNISSE),
                (e, "place", regeln(("HasData", ["", "between 1850 and 1950", "", "luth"])), EREIGNISSE),
                (e, "-date", regeln(("HasType", ["Death"]), ("HasData", ["", "between 1900 and 1910", "", ""])), EREIGNISSE),
                (e, "-date", regeln(("HasTag", ["Blog"])), EREIGNISSE),
                (e, "-date", regeln(("HasTag", ["Gibtesnicht"])), EREIGNISSE),
                (f, "surname", regeln(("HasRelType", ["Married"])), FAMILIEN),
                (f, "-surname", regeln(("HasRelType", ["Unknown"])), FAMILIEN),
                (f, "gramps_id", regeln(("HasRelType", ["Unmarried"])), FAMILIEN),
                (n, "gramps_id", regeln(("HasType", ["Source text"])), NOTIZEN),
                (n, "-text", regeln(("HasType", ["General"])), NOTIZEN),
                (n, "gramps_id", regeln(("MatchesRegexpOf", ["förster"])), NOTIZEN),
                (n, "gramps_id", regeln(("MatchesRegexpOf", ["FÖRSTER"])), NOTIZEN),
                (n, "gramps_id", regeln(("MatchesRegexpOf", ["a.d"])), NOTIZEN),
                (n, "gramps_id", regeln(("MatchesRegexpOf", ["("])), NOTIZEN),
                (n, "type", regeln(("HasType", ["Source text"]), ("MatchesRegexpOf", ["Mai"])), NOTIZEN),
                (e, "-date", regeln(("GibtEsNicht", ["x"])), EREIGNISSE),
                (e, "-date", '{"function":"and"', EREIGNISSE),
                (e, "-date", regeln(("HasData", ["x"])), EREIGNISSE)):
            self.beide(pfad, page=1, pagesize=60, sort=sort, rules=r, **form)
        self.beide(e, page=1, pagesize=60, sort="quatsch", **EREIGNISSE)

    def test_kleinigkeiten(self):
        self.beide("/api/tags/")
        self.beide("/api/types/default/note_types")
        self.beide("/api/types/default/family_relation_types")

    def test_seiten(self):
        voll = dict(profile="all", extend="all", locale="de")
        for art, schritt in (("events", 37), ("families", 3), ("notes", 23), ("citations", 41)):
            handles = sorted(o.handle for o in getattr(self.db, f"iter_{art}")())[::schritt]
            for h in handles:
                self.beide(f"/api/{art}/{h}", **voll)

    def test_verbindungen(self):
        def handles(frage, **q):
            status, antwort, gesamt = frage("/api/people/", **q)
            self.assertEqual(status, 200, (q, antwort))
            return [p["handle"] for p in antwort], gesamt
        ids = sorted(p.gramps_id for p in self.db.iter_people())
        for i, gramps_id in enumerate(ids[::13]):
            for schritte in (0, 1, 2, 3, 4, 6)[i % 2::2]:
                q = dict(rules=oder(("DegreesOfSeparation", [gramps_id, schritte])), keys="handle")
                self.assertEqual(handles(self.frage, **q), handles(lambda p, **q: self.web.anfrage("GET", p, q), **q),
                                 (gramps_id, schritte))
        for a, b in (("I0064", "I0001"), ("I0001", "I0064"), ("I0001", "I0300"), ("I0001", "I0001"), ("I0001", "I9999")):
            q = dict(rules=oder(("RelationshipPathBetween", [a, b])), keys="handle")
            self.assertEqual(handles(self.frage, **q), handles(lambda p, **q: self.web.anfrage("GET", p, q), **q), (a, b))
        q = dict(rules=oder(("DegreesOfSeparation", ["I0064", 1]), ("RelationshipPathBetween", ["I0064", "I0001"])),
                 keys="handle")
        self.assertEqual(handles(self.frage, **q), handles(lambda p, **q: self.web.anfrage("GET", p, q), **q))
        for werte in (["I0064"], ["I0064", 2.5]):
            q = dict(rules=oder(("DegreesOfSeparation", werte)))
            self.assertEqual(self.frage("/api/people/", **q)[0], self.web.anfrage("GET", "/api/people/", q)[0], werte)
        # the families the chart is drawn from; "profile" is left out: Gramps Web fills more of it
        q = dict(rules=oder(("DegreesOfSeparation", ["I0064", 2])), extend=DIAGRAMM["extend"], keys="handle,extended")
        self.beide("/api/people/", **q)

    def test_suche_gleiche_treffer(self):
        def menge(frage, query):
            aus, seite = set(), 1
            while True:
                status, antwort, gesamt = frage("/api/search/", query=query, page=seite, pagesize=100, type=ALLE)
                self.assertEqual(status, 200, (query, antwort))
                aus |= {(t["object_type"], t["handle"]) for t in antwort}
                if len(antwort) < 100:
                    return aus, int(gesamt)
                seite += 1
        woerter = sorted({w.lower() for n in self.db.iter_notes() for w in re.findall(r"\w{4,}", n.get())})[::97]
        fest = ["emma bartels*", "Falkenrath*", "celle*", "taufbuch*", "werkstatt kreuz*", "Wer*", "1890*", "I0064",
                "lüne*", "LUNE*", "bartels emma*", "emma OR hinrich*", '"Heiligen Kreuz"', "förster*", "jon*", "jon",
                "library*", "married*", "birth*", "emma)", "xyzq*", "a-b", "bäcker*", "kirchenbuch*", "E0255",
                "Lüneburg Niedersachsen*", "hans jürgen*", "o'brien", "emma AND bartels", "emma NOT bartels", "(",
                "geburt*", "http*", "jpg*", "gedcom*", "rosskamp", "repository", "general", "10552fca*"]
        for query in fest + woerter:
            dort, n_dort = menge(lambda p, **q: self.web.anfrage("GET", p, q), query)
            hier, n_hier = menge(self.frage, query)
            self.assertEqual(n_hier, n_dort, query)
            self.assertEqual(hier, dort, query)

    def test_suche_treffer_mit_profil(self):
        for query in ("emma bartels*", "celle*", "taufbuch*", "I0064", "library*", "kirchenbuch*", "F0033", "M134",
                      "C1524", "Lüneburg Niedersachsen*", "jon*"):
            q = dict(query=query, page=1, pagesize=20, type=ALLE, profile="all", locale="de")
            _, dort, _ = self.web.anfrage("GET", "/api/search/", q)
            _, hier, _ = self.frage("/api/search/", **q)
            hier = {t["handle"]: t for t in json.loads(json.dumps(hier))}
            gemeinsam = [t for t in dort if t["handle"] in hier]
            self.assertGreater(len(gemeinsam), 0, query)
            for t in gemeinsam:
                self.assertEqual(gleichbar(hier[t["handle"]]), gleichbar(t), (query, t["object"]["gramps_id"]))


if __name__ == "__main__":
    unittest.main()
