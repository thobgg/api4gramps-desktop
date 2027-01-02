#
# Mobile Access - a gramplet that lets the Android app gwAnd read a family tree from Gramps Desktop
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
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
"""
Places, sources, repositories, citations and notes: the requests gwAnd sends for its "More" tab and for the sources of
a person go to a real Gramps Web server and to Mobile Access, and the answers must be the same.

For this the local test tree must be an export of the server's tree, so that both hold the same records with the same
handles: download /api/exporters/gramps/file from the server and import it (gramps -C <name> -i <file>).

Run: GRAMPSHOME=<folder with that tree> MA_BAUM=<name> MA_WEB_URL=http://host:port MA_WEB_USER=<editor account> \
     MA_WEB_PASSFILE=<file with the password> python3 -m unittest tests/test_nachschlagen.py
Without MA_WEB_URL, or with another tree, the comparison is skipped. On the server the test reads; only the test of the
place hierarchy creates three places and deletes them again, also after a failure.
"""
import json
import os
import secrets
import sys
import unittest
import urllib.error
import urllib.request
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_vorschlaege import Grundlage  # noqa: E402

URL = os.environ.get("MA_WEB_URL", "").rstrip("/")
UNGEORDNET = {"references", "backlinks"}  # Verweise: Reihenfolge ist auf beiden Seiten die der Datenbank


def like(feld, text):
    return json.dumps({"rules": [{"name": "MatchesQuery", "values": [f"like({feld}, '%{text}%')"]}]})


def handles_in(handles):
    return json.dumps({"rules": [{"name": "MatchesQuery",
                                  "values": ["handle in [" + ",".join(f'"{h}"' for h in handles) + "]"]}]})


class Web:
    def __init__(self):
        with open(os.environ["MA_WEB_PASSFILE"], encoding="utf-8") as f:
            daten = {"username": os.environ.get("MA_WEB_USER", "editor"), "password": f.read().strip()}
        self.token = None
        self.token = self.anfrage("POST", "/api/token/", rumpf=daten)[1]["access_token"]

    _eine = None

    @classmethod
    def eine(cls):
        """One sign-in for all test classes of a run: Gramps Web limits the number of sign-ins (429)."""
        if cls._eine is None:
            cls._eine = cls()
        return cls._eine

    def anfrage(self, methode, pfad, q=None, rumpf=None):
        kopf = {"Content-Type": "application/json"}
        if self.token:
            kopf["Authorization"] = f"Bearer {self.token}"
        a = urllib.request.Request(URL + pfad + ("?" + urlencode(q) if q else ""), method=methode, headers=kopf,
                                   data=json.dumps(rumpf).encode() if rumpf is not None else None)
        try:
            with urllib.request.urlopen(a, timeout=60) as r:
                text = r.read()
                return r.status, (json.loads(text) if text else None), r.headers.get("X-Total-Count")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace")[:300], None


class SucheTest(Grundlage):
    """Without a server: what the search and the paging do."""

    def hole(self, pfad, **q):
        return self.dienst.bearbeite("GET", pfad + ("?" + urlencode(q) if q else ""),
                                     {"Authorization": f"Bearer {self.token}"}, b"")

    def test_orte_blaettern(self):
        _, erste, kopf = self.hole("/api/places/", page=1, pagesize=10, sort="title", profile="self")
        _, zweite, _ = self.hole("/api/places/", page=2, pagesize=10, sort="title", profile="self")
        self.assertEqual(int(kopf["X-Total-Count"]), self.db.get_number_of_places())
        self.assertEqual(len(erste), 10)
        self.assertFalse({o["handle"] for o in erste} & {o["handle"] for o in zweite})
        titel = [o["title"] for o in erste + zweite]
        self.assertEqual(titel, sorted(titel))
        self.assertNotIn("references", erste[0]["profile"])  # die Liste nennt nicht jedes Ereignis jedes Ortes

    def test_suche_wie_sql_like(self):
        def anzahl(text):
            return int(self.hole("/api/places/", rules=like("name.value", text))[2]["X-Total-Count"])
        self.assertGreater(anzahl("burg"), 0)
        self.assertEqual(anzahl("burg"), anzahl("BURG"))
        self.assertGreater(anzahl("lüne"), 0)
        self.assertEqual(anzahl("LÜNE"), 0)  # wie SQLite: nur A-Z ohne Rücksicht auf Groß und Klein
        self.assertEqual(anzahl("gibtesnichtxyz"), 0)

    def test_unbekanntes_und_kaputtes(self):
        from webapi import Fehler
        for pfad, q, status in (("/api/places/abcdef/", {}, 404), ("/api/notes/abcdef/", {}, 404),
                                ("/api/sources/", {"rules": "{kaputt"}, 400),
                                ("/api/sources/", {"rules": json.dumps({"rules": [{"name": "HasTag", "values": []}]})}, 400),
                                ("/api/places/", {"page": "x"}, 400)):
            with self.assertRaises(Fehler, msg=pfad) as f:
                self.hole(pfad, **q)
            self.assertEqual(f.exception.status, status, (pfad, q))

    def test_ereignisse_nach_handles(self):
        """Früher kamen hier alle Ereignisse des Baums zurück."""
        zwei = [e.handle for e in list(self.db.iter_events())[:2]]
        _, aus, kopf = self.hole("/api/events/", rules=handles_in(zwei + ["abcdef"]), keys="handle,citation_list")
        self.assertEqual([e["handle"] for e in aus], zwei)
        self.assertEqual(set(aus[0]), {"handle", "citation_list"})

    def test_nur_lesen(self):
        from webapi import Fehler
        ort = next(self.db.iter_places())
        for methode in ("PUT", "DELETE"):
            with self.assertRaises(Fehler) as f:
                self.dienst.bearbeite(methode, f"/api/sources/{ort.handle}/", {"Authorization": f"Bearer {self.token}"}, b"{}")
            self.assertEqual(f.exception.status, 422)

    def test_verwandtschaft(self):
        from webapi import Fehler
        fam = next(f for f in self.db.iter_families()
                   if f.get_father_handle() and f.get_mother_handle() and f.get_child_ref_list())
        vater, kind = fam.get_father_handle(), fam.get_child_ref_list()[0].ref
        _, eins, _ = self.hole(f"/api/relations/{kind}/{vater}", locale="de")  # as gwAnd asks, without "/"
        self.assertEqual(eins, {"relationship_string": "Vater", "distance_common_origin": 1, "distance_common_other": 0})
        self.assertEqual(self.hole(f"/api/relations/{kind}/{vater}", locale="en")[1]["relationship_string"], "father")
        _, alle, _ = self.hole(f"/api/relations/{kind}/{vater}/all", locale="de")
        self.assertEqual(alle, [{"relationship_string": "Vater", "common_ancestors": [vater]}])
        _, paar, _ = self.hole(f"/api/relations/{vater}/{fam.get_mother_handle()}/all", locale="de")
        self.assertEqual(paar[0], {"relationship_string": "Ehefrau", "common_ancestors": []})
        self.assertEqual(self.hole(f"/api/relations/{kind}/{kind}", locale="de")[1]["relationship_string"], "")
        with self.assertRaises(Fehler) as f:
            self.hole(f"/api/relations/{kind}/abc123")
        self.assertEqual(f.exception.status, 404)
        self.assertIn("relations", self.hole("/api/metadata/")[1]["server"]["features"])

    def test_quellen_mit_tag(self):
        """The blog of Gramps Web: sources with the tag "Zzprobe"."""
        from gramps.gen.db import DbTxn
        from gramps.gen.lib import Tag
        quellen = sorted(self.db.get_source_handles())[:2]
        with DbTxn("test", self.db) as trans:
            tag = Tag()
            tag.set_name("Zzprobe")
            self.db.add_tag(tag, trans)
            for h in quellen:
                q = self.db.get_source_from_handle(h)
                q.add_tag(tag.handle)
                self.db.commit_source(q, trans)

        def mit(name, art="sources"):
            rules = json.dumps({"rules": [{"name": "HasTag", "values": [name]}]})
            return self.hole(f"/api/{art}/", rules=rules, keys="handle,gramps_id,attribute_list,change,private")
        _, liste, kopf = mit("Zzprobe")
        self.assertEqual(sorted(x["handle"] for x in liste), quellen)
        self.assertEqual(set(liste[0]), {"handle", "gramps_id", "attribute_list", "change", "private"})
        self.assertEqual(kopf["X-Total-Count"], "2")
        self.assertEqual(mit("zzprobe")[1], [])  # the name as it is written
        self.assertEqual(mit("Gibtsnicht")[1], [])
        self.assertEqual(mit("Zzprobe", "notes")[1], [])
        self.assertIn("blog", self.hole("/api/metadata/")[1]["server"]["features"])


@unittest.skipUnless(URL, "MA_WEB_URL nicht gesetzt")
class NachschlagenVergleichTest(Grundlage):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.web = Web.eine()  # einmal anmelden: Gramps Web begrenzt die Zahl der Anmeldungen
        status, liste, _ = cls.web.anfrage("GET", "/api/places/", {"keys": "handle"})
        assert status == 200, liste
        cls.orte_web = {o["handle"] for o in liste}

    def setUp(self):
        super().setUp()
        self.angelegt = []
        if {o.handle for o in self.db.iter_places()} != self.orte_web:
            self.skipTest("Der lokale Testbaum ist kein Export des Baums auf dem Server")

    def tearDown(self):
        for handle in reversed(self.angelegt):
            self.web.anfrage("DELETE", f"/api/places/{handle}")
        super().tearDown()

    def gleichbar(self, x, ohne=(), ungeordnet=False):
        if isinstance(x, dict):
            return {k: self.gleichbar(v, ohne, ungeordnet or k in UNGEORDNET) for k, v in x.items() if k not in ohne}
        if isinstance(x, list):
            aus = [self.gleichbar(v, ohne, ungeordnet) for v in x]
            return sorted(aus, key=lambda v: json.dumps(v, sort_keys=True, ensure_ascii=False)) if ungeordnet else aus
        return x

    def beide(self, pfad, q, ohne=(), nach_handle=False):
        sw, w, nw = self.web.anfrage("GET", pfad, q)
        try:
            sm, m, kopf = self.dienst.bearbeite("GET", pfad + "/?" + urlencode(q), {"Authorization": f"Bearer {self.token}"}, b"")
        except Exception as e:
            self.fail(f"{pfad} {q}: {e!r}")
        self.assertEqual((sw, sm), (200, 200), (pfad, w if sw != 200 else ""))
        if isinstance(w, list):
            self.assertEqual(kopf.get("X-Total-Count"), nw, (pfad, q))
        if nach_handle:  # gleiche Sortierwerte: die Reihenfolge untereinander ist dann beliebig
            m, w = (sorted(x, key=lambda o: o["handle"]) for x in (m, w))
        self.assertEqual(self.gleichbar(m, ohne), self.gleichbar(w, ohne), (pfad, q))
        return m

    def liste(self, art, **q):
        return self.beide(f"/api/{art}", q)

    def eins(self, art, obj, **q):
        return self.beide(f"/api/{art}/{obj.handle}", q)

    # ── Listen, wie gwAnd sie im Reiter „Mehr“ abruft ───────────────────
    def test_orte(self):
        self.liste("places", page=1, pagesize=60, sort="title", locale="de", profile="self")
        self.liste("places", page=2, pagesize=10, sort="title", locale="de", profile="self")
        for text in ("burg", "BURG", "lüne", "LÜNE", "bad b", "gibtesnichtxyz"):
            self.liste("places", page=1, pagesize=60, sort="title", locale="de", profile="self", rules=like("name.value", text))

    def test_quellen(self):
        for seite in (1, 2, 4):
            self.liste("sources", page=seite, pagesize=60, sort="title", locale="de")
        for text in ("buch", "KB ", "uelzen"):
            self.liste("sources", page=1, pagesize=60, sort="title", locale="de", rules=like("title", text))

    def test_archive(self):
        self.liste("repositories", page=1, pagesize=60, sort="name", locale="de")
        for text in ("archiv", "Kirchenbuch"):
            self.liste("repositories", page=1, pagesize=60, sort="name", locale="de", rules=like("name", text))

    # ── Einzelseiten ────────────────────────────────────────────────────
    def test_ortsseiten(self):
        for ort in self.db.iter_places():  # alle: zusammen nennen sie fast jedes Ereignis des Baums
            self.eins("places", ort, profile="all", locale="de")
        self.eins("places", next(self.db.iter_places()), profile="all", locale="en")

    def test_quellenseiten(self):
        quellen = sorted(self.db.iter_sources(), key=lambda o: o.gramps_id)
        mit_archiv = [q for q in quellen if q.get_reporef_list()][:3]
        mit_notiz = [q for q in quellen if q.get_note_list()][:3]
        mit_medien = [q for q in quellen if q.get_media_list()][:2]
        self.assertTrue(mit_archiv and mit_notiz)
        for q in {q.handle: q for q in mit_archiv + mit_notiz + mit_medien + quellen[::40]}.values():
            self.eins("sources", q, profile="all", extend="all", locale="de")

    def test_archivseiten(self):
        for archiv in sorted(self.db.iter_repositories(), key=lambda o: o.gramps_id)[::6]:
            self.eins("repositories", archiv, backlinks="true", locale="de")

    def test_notizen(self):
        for notiz in sorted(self.db.iter_notes(), key=lambda o: o.gramps_id)[::90]:
            self.eins("notes", notiz)

    # ── Quellen einer Person: Zitate und Quellen nach Handles ───────────
    def nach_handles(self, art, objekte, **q):
        m = self.beide(f"/api/{art}", dict(q, rules=handles_in([o.handle for o in objekte])), nach_handle=True)
        self.assertEqual(len(m), len(objekte))

    def test_quellen_einer_person_wie_gwand(self):
        """Reiter „Quellen“ im Profil: Zitate der Ereignisse, dann die Zitate, dann deren Quellen."""
        person = max(self.db.iter_people(), key=lambda p: len(p.get_event_ref_list()))
        ereignisse = [self.db.get_event_from_handle(r.ref) for r in person.get_event_ref_list()]
        m = self.beide("/api/events", {"rules": handles_in([e.handle for e in ereignisse]), "keys": "handle,citation_list"},
                       nach_handle=True)
        self.assertEqual({e["handle"] for e in m}, {e.handle for e in ereignisse})
        zitate = [self.db.get_citation_from_handle(h) for h in dict.fromkeys(h for e in m for h in e["citation_list"])]
        self.assertTrue(zitate)
        self.nach_handles("citations", zitate, profile="self", locale="de")
        quellen = {z.get_reference_handle() for z in zitate}
        self.nach_handles("sources", [self.db.get_source_from_handle(h) for h in quellen], locale="de")

    def test_zitate_und_quellen_nach_handles(self):
        zitate = sorted(self.db.iter_citations(), key=lambda o: o.gramps_id)[::150]
        self.nach_handles("citations", zitate, profile="self", locale="de")
        self.nach_handles("sources", sorted(self.db.iter_sources(), key=lambda o: o.gramps_id)[::30], locale="de")

    # ── Ortshierarchie: im Testbaum gibt es keine, also auf beiden Seiten dieselbe anlegen ──
    def test_ortshierarchie(self):
        from gramps.gen.db import DbTxn
        from gramps.gen.lib.json_utils import data_to_object
        h = {n: secrets.token_hex(13) for n in ("land", "kreis", "stadt")}
        leer = {"_class": "Date", "calendar": 0, "modifier": 0, "quality": 0, "dateval": [0, 0, 0, False], "sortval": 0,
                "newyear": 0, "text": "", "format": None}

        from gramps.gen.lib import Date
        from gramps.gen.lib.json_utils import object_to_dict
        datum = Date()
        datum.set(Date.QUAL_NONE, Date.MOD_ABOUT, Date.CAL_GREGORIAN, (0, 0, 1900, False))
        um_1900 = json.loads(json.dumps(object_to_dict(datum)))

        def ort(name, typ, eltern=(), andere=()):
            return {"_class": "Place", "handle": h[name], "gramps_id": "", "title": "", "long": "", "lat": "",
                    "name": {"_class": "PlaceName", "value": "Zz" + name, "date": leer, "lang": ""},
                    "alt_names": [{"_class": "PlaceName", "value": a, "date": um_1900, "lang": ""} for a in andere],
                    "place_type": typ, "code": "", "alt_loc": [], "urls": [], "media_list": [], "citation_list": [],
                    "note_list": [], "tag_list": [], "private": False, "change": 0,
                    "placeref_list": [{"_class": "PlaceRef", "ref": h[e], "date": leer} for e in eltern]}
        def ort_objekt(d):
            from gramps.gen.lib import PlaceType
            typ = PlaceType()
            typ.set_from_xml_str(d["place_type"])
            return data_to_object(dict(d, place_type={"_class": "PlaceType", "value": typ.value, "string": typ.string}))
        orte = [ort("land", "Country"), ort("kreis", "County", ["land"]), ort("stadt", "City", ["kreis"], ["Altstadtname"])]
        self.angelegt = [h["land"], h["kreis"], h["stadt"]]
        status, antwort, _ = self.web.anfrage("POST", "/api/objects/", rumpf=orte)
        self.assertEqual(status, 201, antwort)
        with DbTxn("Test", self.db) as trans:
            for d in orte:
                self.db.add_place(ort_objekt(d), trans)
        for name in ("stadt", "kreis", "land"):
            self.beide(f"/api/places/{h[name]}", {"profile": "all", "locale": "de"}, ohne=("change", "gramps_id"))
        self.beide("/api/places", {"page": 1, "pagesize": 60, "sort": "title", "locale": "de", "profile": "self",
                                                     "rules": like("name.value", "Zz")}, ohne=("change", "gramps_id"), nach_handle=True)

    def test_verwandtschaft(self):
        """From the home person to every 7th person, both forms, German and English."""
        start = self.db.get_default_person() or self.db.get_person_from_gramps_id("I0001")
        andere = sorted(self.db.get_person_handles())[::7] + [start.handle]
        verwandt = 0
        for sprache in ("de", "en"):
            for h in andere:
                pfad = f"/api/relations/{start.handle}/{h}"
                eins = self.beide(pfad, {"locale": sprache})
                verwandt += bool(eins["relationship_string"])
                sw, w, _ = self.web.anfrage("GET", pfad + "/all", {"locale": sprache})
                sm, m, _ = self.dienst.bearbeite("GET", f"{pfad}/all?locale={sprache}",
                                                 {"Authorization": f"Bearer {self.token}"}, b"")
                self.assertEqual((sw, sm), (200, 200), pfad)
                for x in w + m:  # the order of the common ancestors is not fixed
                    x.get("common_ancestors", []).sort()
                # Gramps Web names a partner in the language of the server ("wife"), whatever was asked for;
                # here it is in the language asked for. Everything else is the same.
                partner = [x for x in m if x and not x["common_ancestors"]]
                if partner:
                    self.assertEqual(len(m), len(w), pfad)
                    self.assertEqual([x for x in m if x not in partner],
                                     [x for x in w if x.get("common_ancestors")], pfad)
                    if sprache == "de":
                        self.assertIn(partner[0]["relationship_string"], ("Ehefrau", "Ehemann"), pfad)
                else:
                    self.assertEqual(m, w, (pfad, sprache))
        self.assertGreater(verwandt, 20)
        self.assertEqual(self.web.anfrage("GET", f"/api/relations/{start.handle}/abc")[0], 404)

    def test_blog(self):
        """What gwAnd asks for the blog: the sources with the tag, then the posts with notes and pictures."""
        def mit(name):
            return {"rules": json.dumps({"rules": [{"name": "HasTag", "values": [name]}]}),
                    "keys": "handle,gramps_id,attribute_list,change,private"}
        beitraege = self.beide("/api/sources", mit("Blog"), nach_handle=True)
        if not beitraege:
            self.skipTest("Auf dem Server liegt kein Beitrag mit dem Tag „Blog“")
        self.assertEqual(self.beide("/api/sources", mit("blog")), [])
        self.assertEqual(self.beide("/api/sources", mit("Gibtsnicht")), [])
        handles = [b["handle"] for b in beitraege]
        voll = self.beide("/api/sources", {"rules": handles_in(handles), "locale": "de", "profile": "all",
                                           "extend": "all"}, nach_handle=True)  # gwAnd orders the posts itself
        self.assertTrue(any(b["extended"]["notes"] and b["extended"]["media"] for b in voll))
        for h in handles:
            self.beide(f"/api/sources/{h}", {"locale": "de", "profile": "all", "extend": "all"})
            for n in self.db.get_source_from_handle(h).get_note_list():
                self.beide(f"/api/notes/{n}", {"locale": "de"})


if __name__ == "__main__":
    unittest.main()
