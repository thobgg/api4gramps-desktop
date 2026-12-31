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
Search over everything, as gwAnd 1.8 asks for it (/api/search/, server feature "search").

Own implementation: a full-text index of SQLite (FTS5) in memory, built from the open family tree at the first
search and again after the tree changed. What is indexed and how a query is read follows what a Gramps Web server
(API 3.26.0) answered to test queries; tests/test_suche.py compares the hits.
"""
import re
import sqlite3

from gramps.gen.display.name import displayer as namen
from gramps.gen.display.place import displayer as orte

import listen
import webapi
from webapi import Fehler, _schluessel, _seite, _sprache, roh

ARTEN = {"person": "people", "family": "families", "event": "events", "place": "places", "source": "sources",
         "citation": "citations", "repository": "repositories", "note": "notes", "media": "media"}


# ── What is indexed for each kind of object ─────────────────────────────────

def _namen(name):
    teile = [name.get_first_name(), name.get_suffix(), name.get_title(), name.get_nick_name(), name.get_call_name(),
             name.get_family_nick_name()]
    for s in name.get_surname_list():
        teile += [s.get_prefix(), s.get_surname(), s.get_connector()]
    return teile


def _attribute(obj):
    return [a.get_value() for a in obj.get_attribute_list()] if hasattr(obj, "get_attribute_list") else []


def _adressen(obj):
    aus = []
    for a in obj.get_address_list():
        aus += [a.get_street(), a.get_locality(), a.get_city(), a.get_county(), a.get_state(), a.get_country(),
                a.get_postal_code(), a.get_phone()]
    return aus


def _urls(obj):
    return [t for u in obj.get_url_list() for t in (u.get_path(), u.get_description())]


def _person_name(db, h):
    return namen.display(db.get_person_from_handle(h)) if h and db.has_person_handle(h) else ""


def texte(db, art, obj):
    """The words by which an object is found."""
    t = [obj.gramps_id]
    if art == "person":
        for name in [obj.get_primary_name()] + obj.get_alternate_names():
            t += _namen(name)
        t += _attribute(obj) + _adressen(obj) + _urls(obj)
    elif art == "family":
        t += [obj.get_relationship().xml_str(), _person_name(db, obj.get_father_handle()),
              _person_name(db, obj.get_mother_handle())] + _attribute(obj)
    elif art == "event":
        t += [obj.get_type().xml_str(), obj.get_description()] + _attribute(obj)
        for klasse, h in db.find_backlink_handles(obj.handle, ["Person", "Family"]):  # whose event it is
            if klasse == "Person" and db.has_person_handle(h):
                p = db.get_person_from_handle(h)
                if any(r.ref == obj.handle and r.get_role().is_primary() for r in p.get_event_ref_list()):
                    t.append(namen.display(p))
            elif klasse == "Family" and db.has_family_handle(h):
                f = db.get_family_from_handle(h)
                if any(r.ref == obj.handle and r.get_role().is_family() for r in f.get_event_ref_list()):
                    t += [_person_name(db, f.get_father_handle()), _person_name(db, f.get_mother_handle())]
    elif art == "place":
        t += [orte.display(db, obj), obj.get_code()] + [n.get_value() for n in obj.get_alternative_names()] + _urls(obj)
    elif art == "source":
        t += [obj.get_title(), obj.get_author(), obj.get_publication_info(), obj.get_abbreviation()] + _attribute(obj)
    elif art == "citation":
        t += [obj.get_page()] + _attribute(obj)
    elif art == "repository":
        t += [obj.get_name(), obj.get_type().xml_str()] + _adressen(obj) + _urls(obj)
    elif art == "note":
        t += [obj.get()]
    elif art == "media":
        t += [obj.get_description(), obj.get_path()] + _attribute(obj)
    return " ".join(x for x in t if x)


class Index:
    """The full-text index of one tree. veraltet = True makes the next search build it again."""

    def __init__(self):
        self.sql = None
        self.veraltet = True

    def bauen(self, db):
        if self.sql is not None:
            self.sql.close()
        self.sql = sqlite3.connect(":memory:")
        self.sql.execute('CREATE VIRTUAL TABLE t USING fts5(art UNINDEXED, handle UNINDEXED, text, '
                         'tokenize="unicode61 remove_diacritics 2")')
        for art, mehr in ARTEN.items():
            self.sql.executemany("INSERT INTO t VALUES (?, ?, ?)",
                                 ((art, o.handle, texte(db, art, o)) for o in getattr(db, f"iter_{mehr}")()))
        self.veraltet = False

    def suchen(self, db, ausdruck, arten):
        if self.sql is None or self.veraltet:
            self.bauen(db)
        marken = ",".join("?" * len(arten))
        # Order: the measure of SQLite for how well a text fits (BM25). People count double: the server answered
        # so for the same word in a person and in an event. The order is close to that of Gramps Web, not equal.
        punkte = "-bm25(t) * (CASE art WHEN 'person' THEN 2 ELSE 1 END)"
        return self.sql.execute(
            f"SELECT art, handle, {punkte} AS p FROM t WHERE t MATCH ? AND art IN ({marken}) ORDER BY p DESC, rowid",
            [ausdruck] + list(arten)).fetchall()


def ausdruck(query):
    """The query of the phone as an expression of FTS5: every word must occur, "OR" between words means either,
    a word ending in * stands for words beginning so. Other signs only separate words. None: nothing to search."""
    gruppen, gruppe = [], []
    for wort in query.split():
        if wort == "OR":
            if gruppe:
                gruppen.append(gruppe)
                gruppe = []
            continue
        if wort == "AND":
            continue
        vorn = wort.endswith("*")
        for i, teil in enumerate(teile := re.findall(r"\w+", wort)):
            gruppe.append(f'"{teil}"' + ("*" if vorn and i == len(teile) - 1 else ""))
    if gruppe:
        gruppen.append(gruppe)
    if not gruppen:
        return None
    return " OR ".join("(" + " AND ".join(g) + ")" for g in gruppen)


# ── The answer ──────────────────────────────────────────────────────────────

def _profil(db, art, obj, loc):
    if art == "person":
        return listen.person_profil_voll(db, obj, loc)
    if art == "family":
        return listen.familie_profil(db, obj, loc, ("all", "ohne_verweise"))
    if art == "event":
        return listen.ereignis_profil(db, obj, loc, ("details", "participants"))
    if art == "place":
        return webapi.ort_profil(db, obj, loc)
    if art == "citation":
        return webapi.zitat_profil(db, obj, loc)
    if art == "repository":
        return {"addresses": [{"date_str": webapi.datum_text(a.get_date_object(), loc)} for a in obj.get_address_list()],
                "gramps_id": obj.gramps_id, "handle": obj.handle, "name": obj.get_name(),
                "type": webapi._art_text(loc, obj.get_type())}
    if art == "media":
        return {"date": webapi.datum_text(obj.get_date_object(), loc), "gramps_id": obj.gramps_id}
    return None


def suche(db, index, q):
    query = q.get("query", "")
    if not query:
        raise Fehler(422, "query: Shorter than minimum length 1.")
    arten = [a for a in q.get("type", ",".join(ARTEN)).split(",") if a]
    if any(a not in ARTEN for a in arten):
        raise Fehler(422, "Unprocessable Entity")
    fts = ausdruck(query)
    treffer = index.suchen(db, fts, arten) if fts else []
    gesamt = len(treffer)
    seite, groesse = _seite(dict(q, pagesize=q.get("pagesize", 20)), gesamt)
    loc = _sprache(q.get("locale"))
    aus = []
    for rang, (art, handle, punkte) in list(enumerate(treffer))[(seite - 1) * groesse: seite * groesse]:
        if not getattr(db, f"has_{art}_handle")(handle):  # deleted since the index was built
            continue
        obj = getattr(db, f"get_{art}_from_handle")(handle)
        d = roh(obj)
        if q.get("profile"):
            profil = _profil(db, art, obj, loc)
            if profil is not None:
                d["profile"] = profil
        aus.append({"handle": handle, "object": d, "object_type": art, "rank": rang, "score": punkte})
    return aus, gesamt
