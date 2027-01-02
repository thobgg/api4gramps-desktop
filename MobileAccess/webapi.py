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
Prototyp: beantwortet die Abfragen, die gwAnd bis zum Profil einer Person stellt, direkt aus einem Gramps-Baum.

Nur Gramps-Bibliothek und Python-Standardbibliothek. Eigene Umsetzung; Antwortformat nach aufgezeichneten Antworten
der Gramps Web API 3.26.0 (keine Codeübernahme aus gramps-web-api, AGPL).
Alle Funktionen hier erwarten, im Thread des Baums aufgerufen zu werden (sqlite3 prüft den Thread).
"""
import importlib
import json
import os
import re
import secrets
import tempfile
import time
from urllib.parse import parse_qs, urlparse

import gramps.gen.lib as glib
from gramps.gen.display.name import displayer as namen
from gramps.gen.display.place import displayer as orte
from gramps.gen.lib.json_utils import object_to_dict
from gramps.gen.lib import EventType, Person
from gramps.gen.utils.place import conv_lat_lon

import medien
from kopplungen import Kopplungen
from vorschlaege import Abgelehnt, FOTO_MAX, KeinBild, Konflikt, Unbekannt, ZuGross
from uebersetzung import _

GESCHLECHT = {Person.MALE: "M", Person.FEMALE: "F", Person.UNKNOWN: "U"}


class Fehler(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status, self.text = status, text


# ── Umwandlung in das JSON der API ─────────────────────────────────────────

def _typ_text(d):
    """{'_class': 'EventType', 'value': 12, 'string': ''} -> 'Birth' (englischer XML-Name wie in der API)."""
    cls = getattr(glib, d["_class"], None)
    if cls is None:
        return d.get("string", "")
    t = cls()
    t.set((d["value"], d.get("string", "")))
    return t.xml_str()


def _api_form(x):
    if isinstance(x, dict):
        if "_class" in x and "value" in x and x["_class"].endswith("Type"):
            return _typ_text(x)
        d = {k: _api_form(v) for k, v in x.items() if k != "_class"}
        if x.get("_class") == "Date":
            d["year"] = x["dateval"][2] if x.get("dateval") else 0
        elif x.get("_class") == "MediaRef" and d.get("rect") is None:
            d["rect"] = []  # as Gramps Web answers: no region = empty list
        elif x.get("_class") == "Media":
            d.pop("thumb", None)  # not part of the answers of Gramps Web
        return d
    if isinstance(x, list):
        return [_api_form(v) for v in x]
    return x


def roh(obj):
    return _api_form(object_to_dict(obj))


def datum_text(dateobj, loc=None):
    """
    Datum wie in der API: 'JJJJ-MM-TT', fehlende Teile weggelassen; leer bei leerem Datum. Mit `loc` wie Gramps Web
    auf Orts- und Quellenseiten: „um 1798“, „von 1916 bis 1918“ in dieser Sprache statt nur des ersten Jahres.
    """
    if dateobj is None or dateobj.is_empty():
        return ""
    if loc is not None and (dateobj.get_modifier() != glib.Date.MOD_NONE or dateobj.get_quality() != glib.Date.QUAL_NONE):
        return loc.date_displayer.display(dateobj)
    if dateobj.is_valid():
        j, m, t = dateobj.get_year(), dateobj.get_month(), dateobj.get_day()
        teile = [f"{j:04d}"] + ([f"{m:02d}"] if m else []) + ([f"{t:02d}"] if m and t else [])
        return "-".join(teile)
    return dateobj.get_text()


# ── Profile ────────────────────────────────────────────────────────────────

def _ereignis_kurz(db, ev, bezug=None, mit_details=False):
    if ev is None:
        return {}
    d = {
        "date": datum_text(ev.get_date_object()),
        "place": orte.display_event(db, ev),
        "place_name": orte.display_event(db, ev),
        "summary": ev.get_description() or "",
        "type": ev.get_type().xml_str(),
    }
    if mit_details:
        d["citations"] = len(ev.get_citation_list())
        d["confidence"] = 0
        if bezug is not None and not bezug.is_empty() and not ev.get_date_object().is_empty():
            d["age"] = (ev.get_date_object() - bezug).format(precision=3)
    return d


def _geburt_tod(db, person):
    def ev(ref):
        return db.get_event_from_handle(ref.ref) if ref else None
    return ev(person.get_birth_ref()), ev(person.get_death_ref())


def person_profil_kurz(db, person, mit_details=False):
    geburt, tod = _geburt_tod(db, person)
    bezug = geburt.get_date_object() if geburt else None
    name = person.get_primary_name()
    return {
        "addresses": [],
        "birth": _ereignis_kurz(db, geburt, bezug, mit_details),
        "death": _ereignis_kurz(db, tod, bezug, mit_details),
        "gramps_id": person.gramps_id,
        "handle": person.handle,
        "name_display": namen.display(person),
        "name_given": name.get_first_name(),
        "name_suffix": name.get_suffix(),
        "name_surname": name.get_surname(),
        "sex": GESCHLECHT.get(person.get_gender(), "U"),
    }


def familie_profil(db, fam, mit_details=True):
    def p(h):
        return person_profil_kurz(db, db.get_person_from_handle(h), mit_details) if h else {}
    evs = [db.get_event_from_handle(r.ref) for r in fam.get_event_ref_list()]
    return {
        "children": [p(r.ref) for r in fam.get_child_ref_list()],
        "divorce": {},
        "events": [_ereignis_kurz(db, e, None, mit_details) for e in evs],
        "family_surname": (db.get_person_from_handle(fam.get_father_handle()).get_primary_name().get_surname()
                           if fam.get_father_handle() else ""),
        "father": p(fam.get_father_handle()),
        "gramps_id": fam.gramps_id,
        "handle": fam.handle,
        "marriage": next((_ereignis_kurz(db, e, None, mit_details) for e in evs
                          if e.get_type() == EventType.MARRIAGE), {}),
        "mother": p(fam.get_mother_handle()),
        "relationship": fam.get_relationship().xml_str(),
    }


def person_profil_voll(db, person):
    d = person_profil_kurz(db, person, True)
    geburt, _ = _geburt_tod(db, person)
    bezug = geburt.get_date_object() if geburt else None
    evs = []
    for r in person.get_event_ref_list():
        e = db.get_event_from_handle(r.ref)
        k = _ereignis_kurz(db, e, bezug, True)
        k["role"] = r.get_role().xml_str()
        evs.append(k)
    d["events"] = evs
    d["families"] = [familie_profil(db, db.get_family_from_handle(h)) for h in person.get_family_handle_list()]
    eltern = person.get_parent_family_handle_list()
    d["primary_parent_family"] = familie_profil(db, db.get_family_from_handle(eltern[0])) if eltern else {}
    d["other_parent_families"] = [familie_profil(db, db.get_family_from_handle(h)) for h in eltern[1:]]
    d["references"] = {"family": []}
    return d


# extend=<list> like Gramps Web: which entry of "extended" each value fills
_ERWEITERN = {"citation_list": "citations", "event_ref_list": "events", "family_list": "families",
              "media_list": "media", "note_list": "notes", "parent_family_list": "parent_families",
              "person_ref_list": "people", "primary_parent_family": "primary_parent_family", "tag_list": "tags"}


def person_erweitert(db, person, extend="all"):
    def liste(get, handles):
        return [roh(get(h)) for h in handles]
    eltern = person.get_parent_family_handle_list()
    teile = {
        "citations": lambda: liste(db.get_citation_from_handle, person.get_citation_list()),
        "events": lambda: liste(db.get_event_from_handle, [r.ref for r in person.get_event_ref_list()]),
        "families": lambda: liste(db.get_family_from_handle, person.get_family_handle_list()),
        "media": lambda: liste(db.get_media_from_handle, [r.ref for r in person.get_media_list()]),
        "notes": lambda: liste(db.get_note_from_handle, person.get_note_list()),
        "parent_families": lambda: liste(db.get_family_from_handle, eltern),
        "people": lambda: liste(db.get_person_from_handle, [r.ref for r in person.get_person_ref_list()]),
        "primary_parent_family": lambda: roh(db.get_family_from_handle(eltern[0])) if eltern else {},
        "tags": lambda: liste(db.get_tag_from_handle, person.get_tag_list()),
    }
    gewuenscht = extend.split(",")
    namen_ = teile if "all" in gewuenscht else [_ERWEITERN[w] for w in gewuenscht if w in _ERWEITERN]
    return {n: teile[n]() for n in namen_}


# ── Lebenslauf (eigene, vereinfachte Fassung: eigene Ereignisse, Familienereignisse, Partner und Kinder) ──

def _koord(ort):
    """Gramps speichert z. B. 'N52.6226'; die API liefert Dezimalgrad als Zahl."""
    lat, lon = conv_lat_lon(ort.get_latitude(), ort.get_longitude(), "D.D8")
    return (float(lat), float(lon)) if lat and lon else (None, None)


_SPRACHEN = {}


def _sprache(code):
    """GrampsLocale for the locale parameter of gwAnd (e.g. "en"), like Gramps Web; without it the language of Gramps."""
    from gramps.gen.const import GRAMPS_LOCALE
    if not code or not re.fullmatch(r"[a-z]{2,3}([_-][A-Za-z]{2})?", code):
        return GRAMPS_LOCALE
    if code not in _SPRACHEN:
        from gramps.gen.utils.grampslocale import GrampsLocale
        _SPRACHEN[code] = GrampsLocale(lang=code.replace("-", "_"))
    return _SPRACHEN[code]


def _verwandtschaft(db, von, zu, loc):
    from gramps.gen.relationship import get_relationship_calculator
    return get_relationship_calculator(reinit=True, clocale=loc).get_one_relationship(db, von, zu, olocale=loc) or ""


def verwandtschaft(db, h1, h2, q, alle):
    """What gwAnd asks for: /api/relations/<h1>/<h2> (the closest relationship, for the head of a profile) and
    …/all (every relationship with the common ancestors). Shape recorded from Gramps Web 3.26.0, computed by the
    relationship calculator of Gramps."""
    from gramps.gen.relationship import get_relationship_calculator
    for h in (h1, h2):
        if not db.has_person_handle(h):
            raise Fehler(404, f"Person {h} not found")
    von, zu = db.get_person_from_handle(h1), db.get_person_from_handle(h2)
    loc = _sprache(q.get("locale"))
    rechner = get_relationship_calculator(reinit=True, clocale=loc)
    if not alle:
        text, a, b = rechner.get_one_relationship(db, von, zu, extra_info=True, olocale=loc)
        return {"relationship_string": text or "", "distance_common_origin": a, "distance_common_other": b}
    rechner._locale = loc  # get_all_relationships takes no language; it uses the one of the last call
    texte, vorfahren = rechner.get_all_relationships(db, von, zu)
    # Gramps Web answers [{}] if there is no relationship; gwAnd drops entries without text and ancestors
    return [{"relationship_string": t, "common_ancestors": list(v)} for t, v in zip(texte, vorfahren)] or [{}]


def lebenslauf(db, person, sprache=None):
    loc = _sprache(sprache)

    def art(ev):
        return loc.translation.sgettext(ev.get_type().xml_str())
    geburt, _ = _geburt_tod(db, person)
    bezug = geburt.get_date_object() if geburt else None

    def eintrag(ev, rolle, label, wer):
        d = ev.get_date_object()
        ort = db.get_place_from_handle(ev.get_place_handle()) if ev.get_place_handle() else None
        return {
            "age": (d - bezug).format(precision=3, dlocale=loc) if bezug and not bezug.is_empty() and not d.is_empty() else "",
            "date": datum_text(d),
            "description": ev.get_description(),
            "gramps_id": ev.gramps_id,
            "handle": ev.handle,
            "label": label,
            "media": [],
            "person": wer,
            "place": ({"display_name": orte.display(db, ort), "gramps_id": ort.gramps_id, "handle": ort.handle,
                       "lat": _koord(ort)[0], "long": _koord(ort)[1],
                       "name": orte.display(db, ort), "type": ort.get_type().xml_str(),
                       "alternate_names": [], "alternate_place_names": [], "direct_parent_places": [],
                       "parent_places": []} if ort else {}),
            "role": rolle,
            "type": ev.get_type().xml_str(),
            "_sort": d.get_sort_value(),
        }

    selbst = {"relationship": "self"}
    liste = [eintrag(db.get_event_from_handle(r.ref), r.get_role().xml_str(), art(db.get_event_from_handle(r.ref)), selbst)
             for r in person.get_event_ref_list()]
    for fh in person.get_family_handle_list():
        fam = db.get_family_from_handle(fh)
        for r in fam.get_event_ref_list():
            ev = db.get_event_from_handle(r.ref)
            liste.append(eintrag(ev, "Family", art(ev), selbst))
        partner_h = fam.get_mother_handle() if fam.get_father_handle() == person.handle else fam.get_father_handle()
        for h in [partner_h] + [c.ref for c in fam.get_child_ref_list()]:
            if not h:
                continue
            p = db.get_person_from_handle(h)
            g, t = _geburt_tod(db, p)
            # Like Gramps Web (timeline.py): relationship in the language of Gramps, e.g. "Birth (Wife)"
            rolle = _verwandtschaft(db, person, p, loc)
            wer = dict(person_profil_kurz(db, p), relationship=rolle)
            for ev in (g, t):
                if ev:
                    liste.append(eintrag(ev, "Primary", f"{art(ev)} ({rolle[:1].upper() + rolle[1:]})", wer))
    liste = [e for e in liste if e["date"]] + [e for e in liste if not e["date"]]
    liste.sort(key=lambda e: e["_sort"] or 10**9)
    for e in liste:
        e.pop("_sort")
    return liste


# ── Listen ─────────────────────────────────────────────────────────────────

def _personenregel(name):
    """Filter rule of Gramps itself by class name, as Gramps Web does (gramps_webapi/api/resources/filters.py)."""
    import gramps.gen.filters.rules.person as regeln
    from gramps.gen.filters.rules import Rule
    cls = getattr(regeln, name or "", None)
    if isinstance(cls, type) and issubclass(cls, Rule) and getattr(cls, "name", None):
        return cls
    raise Fehler(400, _("This filter is not supported yet") + f": {name}")


def _mitglieder(db, familie, eltern=True, kinder=True):
    if not db.has_family_handle(familie):
        return []
    f = db.get_family_from_handle(familie)
    return ([h for h in (f.get_father_handle(), f.get_mother_handle()) if h] if eltern else []) + \
        ([c.ref for c in f.get_child_ref_list()] if kinder else [])


def umkreis(db, gramps_id, schritte):
    """
    Handles of the people up to `schritte` steps away from a person. One step leads to everybody in a family of the
    person: partners and children, parents, siblings and half-siblings. This is what the rule DegreesOfSeparation of Gramps Web
    answered to test queries; Gramps Desktop has no such rule. gwAnd draws its relationship chart from it.
    """
    person = db.get_person_from_gramps_id(gramps_id)
    if person is None:
        return set()
    gefunden, rand = {person.handle}, [person.handle]
    for _ in range(schritte):
        naechste = []
        for h in rand:
            p = db.get_person_from_handle(h)
            nachbarn = []
            for fh in p.get_family_handle_list():  # partners and children
                nachbarn += _mitglieder(db, fh)
            for fh in p.get_parent_family_handle_list():  # parents, siblings and half-siblings
                eltern = _mitglieder(db, fh, kinder=False)
                nachbarn += _mitglieder(db, fh)
                for e in eltern:
                    if db.has_person_handle(e):
                        for fh2 in db.get_person_from_handle(e).get_family_handle_list():
                            nachbarn += _mitglieder(db, fh2, eltern=False)
            for n in nachbarn:
                if n not in gefunden and db.has_person_handle(n):
                    gefunden.add(n)
                    naechste.append(n)
        rand = naechste
    return gefunden


def personen_nach_regeln(db, regeln):
    """
    Flat filter like Gramps Web: {"function": "and|or|one", "invert": bool, "rules": [{"name", "values", "regex"}]}.
    Rules are the person rules of Gramps (e.g. IsLessThanNthGenerationAncestorOf, SearchName); MatchesQuery only in
    the form gwAnd uses for reloading: 'handle in [...]'.
    """
    from gramps.gen.filters import GenericFilterFactory
    try:
        r = json.loads(regeln)
    except ValueError:
        raise Fehler(400, "Invalid rules")
    liste = r.get("rules", [])
    if len(liste) == 1 and liste[0].get("name") == "MatchesQuery" and not r.get("invert"):
        return [h for h in re.findall(r'"([0-9a-f]+)"', liste[0]["values"][0]) if db.has_person_handle(h)]
    alle = list(db.iter_person_handles())
    mengen = []
    for regel in liste:
        if "name" not in regel:
            raise Fehler(400, _("This filter is not supported yet"))
        if regel["name"] == "MatchesQuery":
            mengen.append(set(re.findall(r'"([0-9a-f]+)"', (regel.get("values") or [""])[0])))
            continue
        if regel["name"] == "DegreesOfSeparation":
            try:
                werte = regel.get("values") or []
                mengen.append(umkreis(db, str(werte[0]), int(str(werte[1]))))
            except (IndexError, ValueError):
                raise Fehler(422, "Rule DegreesOfSeparation could not be evaluated")
            continue
        cls = _personenregel(regel["name"])
        werte = [str(v) for v in regel.get("values", [])][: len(cls.labels)]
        filt = GenericFilterFactory("Person")()
        filt.add_rule(cls(werte, use_regex=bool(regel.get("regex", False))))
        mengen.append(set(filt.apply(db, id_list=alle)))
    funktion = r.get("function", "and")
    if not mengen:
        treffer = set(alle)
    elif funktion == "or":
        treffer = set().union(*mengen)
    elif funktion == "one":
        treffer = {h for h in alle if sum(h in m for m in mengen) == 1}
    else:
        treffer = set(alle).intersection(*mengen)
    if r.get("invert"):
        treffer = set(alle) - treffer
    return sorted(treffer, key=lambda h: db.get_person_from_handle(h).gramps_id)  # the order of Gramps Web


# Limits for a request, checked before anybody has signed in. gwAnd sends a few kilobytes of JSON at most.
MAX_RUMPF = 1024 * 1024  # bytes of request body; more -> 413
WARTEZEIT_SEKUNDEN = 30  # a connection that sends nothing for this long is closed


def fassung():
    """Version of Mobile Access, read from the registration file next to this module (its only place); "" if unreadable."""
    try:
        with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "mobileaccess.gpr.py"),
                  encoding="utf-8") as f:
            m = re.search(r'^\s*version="([^"]+)"', f.read(), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


FOTO_WEG = "/api/desktop/media"  # the only request with a large body: a picture from gwAnd


def rumpf_lesen(kopf, rfile, pfad=""):
    """Request body according to Content-Length. Raises Fehler 400 for an unusable length and 413 for too much."""
    try:
        laenge = int(kopf.get("Content-Length") or 0)
    except ValueError:
        raise Fehler(400, "Invalid Content-Length")
    if laenge < 0:
        raise Fehler(400, "Invalid Content-Length")
    if laenge > (FOTO_MAX if urlparse(pfad).path.rstrip("/") == FOTO_WEG else MAX_RUMPF):
        raise Fehler(413, "Request too large")
    return rfile.read(laenge) if laenge else b""


def _json(rumpf):
    """Rumpf einer Anfrage als JSON; Unlesbares ist ein Fehler des Aufrufers (400), kein Fehler des Dienstes."""
    try:
        return json.loads(rumpf or b"null")
    except ValueError:
        raise Fehler(400, "Invalid JSON")


def _seite(q, gesamt):
    """(Seite, Größe) aus page und pagesize; ohne pagesize alles auf einer Seite."""
    try:
        seite, groesse = int(q.get("page", 1)), int(q.get("pagesize", 0) or gesamt or 1)
    except ValueError:
        raise Fehler(400, "Invalid page or pagesize")
    if seite < 1 or groesse < 1:
        raise Fehler(400, "Invalid page or pagesize")
    return seite, groesse


def _schluessel(d, keys):
    if not keys:
        return d
    erlaubt = keys.split(",")
    return {k: v for k, v in d.items() if k in erlaubt}


def personen_liste(db, q):
    if "rules" in q:
        personen = [db.get_person_from_handle(h) for h in personen_nach_regeln(db, q["rules"])]
    else:
        personen = list(db.iter_people())
    sortierung = q.get("sort", "")
    if sortierung == "-change":
        personen.sort(key=lambda p: -p.change)
    elif sortierung == "name":
        personen.sort(key=lambda p: namen.sort_string(p.get_primary_name()))
    gesamt = len(personen)
    seite, groesse = _seite(q, gesamt)
    personen = personen[(seite - 1) * groesse: seite * groesse]
    aus = []
    for p in personen:
        d = roh(p)
        if q.get("profile"):
            d["profile"] = person_profil_kurz(db, p)
        if q.get("extend"):
            d["extended"] = person_erweitert(db, p, q["extend"])
        aus.append(_schluessel(d, q.get("keys")))
    return aus, gesamt


def familien_liste(db, q):
    """Families by handle (MatchesQuery 'handle in [...]', as gwAnd asks for marriage dates in the tree) or all."""
    if "rules" in q:
        try:
            r = json.loads(q["rules"])
        except ValueError:
            raise Fehler(400, "Invalid rules")
        regeln = r.get("rules", [])
        if len(regeln) != 1 or regeln[0].get("name") != "MatchesQuery" or r.get("invert"):
            raise Fehler(400, _("This filter is not supported yet"))
        handles = [h for h in re.findall(r'"([0-9a-f]+)"', regeln[0]["values"][0]) if db.has_family_handle(h)]
        familien = [db.get_family_from_handle(h) for h in handles]
    else:
        familien = list(db.iter_families())
    gesamt = len(familien)
    seite, groesse = _seite(q, gesamt)
    aus = []
    for fam in familien[(seite - 1) * groesse: seite * groesse]:
        d = roh(fam)
        if q.get("profile"):
            d["profile"] = familie_profil(db, fam, False)
        aus.append(_schluessel(d, q.get("keys")))
    return aus, gesamt


def medien_liste(db, q):
    alle = list(db.iter_media())
    if q.get("sort", "") == "-change":
        alle.sort(key=lambda m: -m.change)
    gesamt = len(alle)
    seite, groesse = _seite(q, gesamt)
    return [_schluessel(roh(m), q.get("keys")) for m in alle[(seite - 1) * groesse: seite * groesse]], gesamt


def medium_profil(db, m):
    """Who shows this medium: people and families (references to events are not listed yet)."""
    personen, familien = [], []
    for klasse, h in db.find_backlink_handles(m.handle):
        if klasse == "Person":
            personen.append(person_profil_kurz(db, db.get_person_from_handle(h)))
        elif klasse == "Family":
            familien.append(familie_profil(db, db.get_family_from_handle(h), False))
    return {"date": datum_text(m.get_date_object()),
            "references": {"person": personen, "event": [], "family": familien}}


def ereignisse_liste(db, q):
    """
    Jahrestage: dates='*/M/*' -> alle Ereignisse in Monat M. Mit rules (MatchesQuery 'handle in [...]') nur diese
    Ereignisse: so fragt gwAnd die Zitate der Ereignisse einer Person ab.
    """
    m = re.fullmatch(r"\*/(\d+)/\*", q.get("dates", ""))
    if "rules" in q:
        abfrage = _abfrage(q["rules"])
        if abfrage[0] != "handles":
            raise Fehler(400, _("This filter is not supported yet"))
        evs = [db.get_event_from_handle(h) for h in abfrage[1] if db.has_event_handle(h)]
    else:
        evs = list(db.iter_events())
    if m:
        monat = int(m.group(1))
        evs = [e for e in evs if e.get_date_object().is_valid() and e.get_date_object().get_month() == monat]
    aus = []
    for e in evs:
        d = roh(e)
        if q.get("profile") and "rules" in q:
            # events by handle: the timeline of gwAnd takes its labels from here ("Birth - Surname, Given" and the
            # date), in the language of the request
            import listen
            d["profile"] = listen.ereignis_profil(db, e, _sprache(q.get("locale")), listen._teile(q))
        elif q.get("profile"):
            d["profile"] = dict(_ereignis_kurz(db, e, None, True), participants={"people": [], "families": []},
                                references={})
        aus.append(_schluessel(d, q.get("keys")))
    return aus, len(aus)


def orte_koordinaten(db):
    """All places that have coordinates, with their full name, for the map of gwAnd: [{handle, name, lat, long}]."""
    aus = []
    for ort in db.iter_places():
        lat, lon = _koord(ort)
        if lat is not None:
            aus.append({"handle": ort.handle, "lat": lat, "long": lon, "name": orte.display(db, ort)})
    return aus


def uebersetzungen(sprache, strings):
    """[{original, translation}] in one of the languages of Gramps; a word Gramps does not know comes back as it is."""
    from gramps.gen.const import GRAMPS_LOCALE
    if sprache != "en" and sprache not in GRAMPS_LOCALE.get_language_dict().values():
        raise Fehler(404, "Not found")
    try:
        woerter = json.loads(strings)
        if not isinstance(woerter, list) or not all(isinstance(w, str) for w in woerter):
            raise ValueError
    except (ValueError, TypeError):
        raise Fehler(422, "strings: a JSON list of texts expected")
    uebersetze = _sprache(sprache).translation.sgettext
    return [{"original": w, "translation": uebersetze(w) if w else w} for w in woerter]


# ── Places, sources, repositories, citations, notes (read only) ─────────────
# The requests gwAnd sends for its "More" tab and for the sources of a person. Answers follow recorded answers of
# Gramps Web API 3.26.0; tests/test_vergleich.py sends the same requests to both and compares.

_ARTEN = {"places": ("place", "places"), "sources": ("source", "sources"), "repositories": ("repository", "repositories"),
          "citations": ("citation", "citations"), "notes": ("note", "notes")}
_GROSS_ASCII = {ord(c): ord(c) + 32 for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}


def _klein(text):
    """Like SQL LIKE in SQLite, which Gramps Web uses: only A-Z are compared without regard to case."""
    return text.translate(_GROSS_ASCII)


def _feld(d, pfad):
    for teil in pfad.split("."):
        d = d.get(teil) if isinstance(d, dict) else None
    return d


def _abfrage(rules):
    """The filters of gwAnd: one MatchesQuery -> ("handles", [..]) or ("like", field, text); one HasTag (the blog:
    sources with the tag "Blog") -> ("tag", name)."""
    try:
        r = json.loads(rules)
        regeln = r.get("rules", [])
        name = regeln[0].get("name") if len(regeln) == 1 else None
        wert = regeln[0]["values"][0] if name in ("MatchesQuery", "HasTag") else None
    except (ValueError, AttributeError, KeyError, IndexError, TypeError):
        raise Fehler(400, "Invalid rules")
    if not isinstance(wert, str) or r.get("invert"):
        raise Fehler(400, _("This filter is not supported yet"))
    if name == "HasTag":
        return "tag", wert
    m = re.fullmatch(r"handle in \[(.*)\]", wert)
    if m:
        return "handles", list(dict.fromkeys(re.findall(r'"([0-9a-f]+)"', m.group(1))))
    m = re.fullmatch(r"like\(([a-z_.]+), '%(.*)%'\)", wert, re.S)
    if m:
        return "like", m.group(1), m.group(2)
    raise Fehler(400, _("This filter is not supported yet"))


def _ortsregel(rules):
    """True if the filter names something else than the two rules read by _abfrage."""
    try:
        return any(r.get("name") not in ("MatchesQuery", "HasTag") for r in json.loads(rules).get("rules", []))
    except (ValueError, AttributeError, TypeError):
        return False


def _art_text(loc, typ):
    return loc.translation.sgettext(typ.xml_str())


def _ereignis_titel(db, ev, loc):
    """"Birth - Surname, Given" or "Marriage - A and B": the type and whose event it is, as Gramps Web summarizes."""
    wer = []
    for klasse, h in db.find_backlink_handles(ev.handle, ["Person", "Family"]):
        if klasse == "Person" and db.has_person_handle(h):
            p = db.get_person_from_handle(h)
            if any(r.ref == ev.handle and r.get_role().is_primary() for r in p.get_event_ref_list()):
                wer.append(namen.display(p))
        elif klasse == "Family" and db.has_family_handle(h):
            f = db.get_family_from_handle(h)
            if any(r.ref == ev.handle and r.get_role().is_family() for r in f.get_event_ref_list()):
                paar = [namen.display(db.get_person_from_handle(x)) for x in (f.get_father_handle(), f.get_mother_handle())
                        if x and db.has_person_handle(x)]
                wer.append((" %s " % loc.translation.sgettext("and")).join(paar))
    typ = _art_text(loc, ev.get_type())
    return f"{typ} - {', '.join(w for w in wer if w)}" if any(wer) else typ


def _ort_kurz(db, ort, loc):
    lat, lon = _koord(ort)
    return {"alternate_names": [n.get_value() for n in ort.get_alternative_names()],
            "alternate_place_names": [{"date_str": datum_text(n.get_date_object(), loc), "value": n.get_value()}
                                      for n in ort.get_alternative_names()],
            "gramps_id": ort.gramps_id, "lat": lat or 0, "long": lon or 0, "name": ort.get_name().get_value(),
            "type": _art_text(loc, ort.get_type())}


def _ort_eltern(db, ort):
    """All places above this one, nearest first; each place once (Gramps allows several parents)."""
    gesehen, aus, warten = {ort.handle}, [], [ort]
    while warten:
        for ref in warten.pop(0).get_placeref_list():
            if ref.ref not in gesehen and db.has_place_handle(ref.ref):
                gesehen.add(ref.ref)
                oben = db.get_place_from_handle(ref.ref)
                aus.append(oben)
                warten.append(oben)
    return aus


def ort_profil(db, ort, loc, verweise=False):
    d = _ort_kurz(db, ort, loc)
    d["direct_parent_places"] = [
        {"date_str": datum_text(ref.get_date_object(), loc), "place": _ort_kurz(db, db.get_place_from_handle(ref.ref), loc)}
        for ref in ort.get_placeref_list() if db.has_place_handle(ref.ref)]
    d["parent_places"] = [_ort_kurz(db, o, loc) for o in _ort_eltern(db, ort)]
    if verweise:
        d["references"] = _verweise(db, ort.handle, loc)
    return d


def zitat_profil(db, zitat, loc):
    d = {"date": datum_text(zitat.get_date_object(), loc), "gramps_id": zitat.gramps_id, "page": zitat.get_page()}
    h = zitat.get_reference_handle()
    if h and db.has_source_handle(h):
        q = db.get_source_from_handle(h)
        d["source"] = {"author": q.get_author(), "gramps_id": q.gramps_id, "pubinfo": q.get_publication_info(),
                       "title": q.get_title()}
    return d


def _verweise(db, handle, loc):
    """Who refers to this object, grouped like Gramps Web: {"event": [...], "place": [...], "citation": [...]}."""
    aus = {}
    for klasse, h in db.find_backlink_handles(handle):
        if klasse == "Event" and db.has_event_handle(h):
            ev = db.get_event_from_handle(h)
            eintrag = dict(_ereignis_kurz(db, ev), type=_art_text(loc, ev.get_type()), summary=_ereignis_titel(db, ev, loc),
                           date=datum_text(ev.get_date_object(), loc))
        elif klasse == "Place" and db.has_place_handle(h):
            eintrag = ort_profil(db, db.get_place_from_handle(h), loc)
        elif klasse == "Citation" and db.has_citation_handle(h):
            eintrag = zitat_profil(db, db.get_citation_from_handle(h), loc)
        else:
            continue
        aus.setdefault(klasse.lower(), []).append(eintrag)
    return aus


def _nachschlag_form(db, art, obj, q, loc, einzeln):
    d = roh(obj)
    profil = q.get("profile")
    if profil and art == "places":
        d["profile"] = ort_profil(db, obj, loc, verweise=einzeln and profil == "all")
    elif profil and art == "citations":
        d["profile"] = zitat_profil(db, obj, loc)
    elif profil and art == "sources":
        d["profile"] = {"references": _verweise(db, obj.handle, loc)}
    if q.get("extend") and art == "sources":
        def liste(hat, hole, handles):
            return [roh(hole(h)) for h in handles if hat(h)]
        d["extended"] = {
            "media": liste(db.has_media_handle, db.get_media_from_handle, [m.ref for m in obj.get_media_list()]),
            "notes": liste(db.has_note_handle, db.get_note_from_handle, obj.get_note_list()),
            "repositories": liste(db.has_repository_handle, db.get_repository_from_handle,
                                  [r.ref for r in obj.get_reporef_list()]),
            "tags": liste(db.has_tag_handle, db.get_tag_from_handle, obj.get_tag_list())}
    if q.get("backlinks"):
        d["backlinks"] = {}
        for klasse, h in db.find_backlink_handles(obj.handle):
            d["backlinks"].setdefault(klasse.lower(), []).append(h)
    return _schluessel(d, q.get("keys"))


def nachschlag_liste(db, art, q):
    ein, mehr = _ARTEN[art]
    hat, hole = getattr(db, f"has_{ein}_handle"), getattr(db, f"get_{ein}_from_handle")
    loc = _sprache(q.get("locale"))
    if "rules" in q and art == "places" and _ortsregel(q["rules"]):
        import listen  # a place rule of Gramps itself, e.g. IsEnclosedBy for "places inside this one"
        objekte = [hole(h) for h in listen.gefiltert(db, "places", q["rules"])]
        objekte.sort(key=lambda o: o.gramps_id)
    elif "rules" in q:
        abfrage = _abfrage(q["rules"])
        if abfrage[0] == "handles":
            objekte = [hole(h) for h in abfrage[1] if hat(h)]
        elif abfrage[0] == "tag":  # the name as it is written, like the filter rule of Gramps
            tag = db.get_tag_from_name(abfrage[1])
            objekte = [o for o in getattr(db, f"iter_{mehr}")() if tag and tag.handle in o.get_tag_list()]
        else:
            feld, text = abfrage[1], _klein(abfrage[2])
            objekte = [o for o in getattr(db, f"iter_{mehr}")()
                       if isinstance(w := _feld(roh(o), feld), str) and text in _klein(w)]
    else:
        objekte = list(getattr(db, f"iter_{mehr}")())
    sortierung = q.get("sort", "")
    feld = sortierung.lstrip("-")
    if feld == "change":
        objekte.sort(key=lambda o: o.change, reverse=sortierung.startswith("-"))
    elif feld:
        def schluessel(o):
            w = _feld(roh(o), feld)
            return loc.sort_key(w if isinstance(w, str) else "")
        objekte.sort(key=schluessel, reverse=sortierung.startswith("-"))
    gesamt = len(objekte)
    seite, groesse = _seite(q, gesamt)
    return [_nachschlag_form(db, art, o, q, loc, False) for o in objekte[(seite - 1) * groesse: seite * groesse]], gesamt


def nachschlag_eins(db, art, handle, q):
    ein, _mehr = _ARTEN[art]
    if not getattr(db, f"has_{ein}_handle")(handle):
        raise Fehler(404, "Not found")
    return _nachschlag_form(db, art, getattr(db, f"get_{ein}_from_handle")(handle), q, _sprache(q.get("locale")), True)


# ── Verteiler ──────────────────────────────────────────────────────────────

EREIGNIS_TYPEN = [EventType(i).xml_str() for i, _, _ in EventType._DATAMAP]


# Export formats: what gwAnd offers and Gramps Desktop brings along (module in gramps.plugins.export, function, type
# of the file as Gramps Web names it). GEDCOM 7 ("ged7") is not part of Gramps 6.0.
EXPORTE = {"gramps": ("exportxml", "export_data", "application/x-gramps-xml"),
           "ged": ("exportgedcom", "export_data", "application/x-gedcom"),
           "csv": ("exportcsv", "exportData", "text/x-comma-separated-values; charset=utf-8")}
EXPORT_BLEIBT_SEKUNDEN = 900  # how long a finished file waits for the phone


def exportieren(db, fmt):
    """The whole tree as a file, written by the exporter of Gramps Desktop -> bytes."""
    from gramps.gen.user import User
    modul, funktion, _mime = EXPORTE[fmt]
    with tempfile.TemporaryDirectory() as ordner:
        pfad = os.path.join(ordner, "export." + fmt)
        ok = getattr(importlib.import_module("gramps.plugins.export." + modul), funktion)(db, pfad, User())
        if not ok or not os.path.isfile(pfad):
            raise Fehler(500, "Export failed")
        with open(pfad, "rb") as f:
            return f.read()


class Dienst:
    def __init__(self, db, passwort, baumname, vorschlaege=None, kopplungen=None):
        self.db, self.passwort, self.baumname = db, passwort, baumname
        # Paired phones (access and refresh tokens); without a folder only in memory
        self.kopplungen = kopplungen if kopplungen is not None else Kopplungen()
        # Aufruf nach jeder erfolgreichen Anmeldung: das Gramplet tauscht dann den Code (Einmal-Code fürs Koppeln)
        self.nach_anmeldung = None
        self.vorschlaege = vorschlaege
        # Called after the phone changed the bookmarks: the Gramplet then redraws the menu of Gramps
        self.nach_lesezeichen = None
        self.zeigen = None  # the list "look at this" (module zeigen); the Gramplet sets it
        self.suchindex = None  # full-text index for /api/search/, built at the first search
        self.exporte = {}  # id of the task -> (name in the address, name for the phone, type, bytes, time)

    def export_starten(self, fmt):
        """Like Gramps Web: the answer names a task, the task names the file. Here the file is ready at once."""
        if fmt not in EXPORTE:
            raise Fehler(404, "Not Found")
        jetzt = time.time()
        self.exporte = {}  # one file at a time: a tree can be large
        daten = exportieren(self.db, fmt)
        aufgabe = secrets.token_hex(16)
        baum = re.sub(r"[^A-Za-z0-9_-]+", "-", self.baumname).strip("-") or "tree"
        self.exporte[aufgabe] = (f"{secrets.token_hex(16)}.{fmt}", f"{baum}-{time.strftime('%Y-%m-%d')}.{fmt}",
                                 EXPORTE[fmt][2], daten, jetzt)
        return {"task": {"href": f"/api/tasks/{aufgabe}", "id": aufgabe}}

    def _export_gueltig(self):
        self.exporte = {k: v for k, v in self.exporte.items() if time.time() - v[4] < EXPORT_BLEIBT_SEKUNDEN}

    def aufgabe(self, aufgabe):
        self._export_gueltig()
        if aufgabe not in self.exporte:
            raise Fehler(404, "Not found")
        adresse, name, _mime, _daten, _zeit = self.exporte[aufgabe]
        fmt = adresse.rsplit(".", 1)[1]
        ergebnis = json.dumps({"file_name": name, "file_type": "." + fmt,
                               "url": f"/api/exporters/{fmt}/file/processed/{adresse}", "messages": []})
        return {"state": "SUCCESS", "status": "succeeded", "task_id": aufgabe, "info": ergebnis, "result": ergebnis,
                "result_object": json.loads(ergebnis)}

    def export_datei(self, fmt, adresse):
        self._export_gueltig()
        for name, _fuer_handy, mime, daten, _zeit in self.exporte.values():
            if name == adresse and adresse.endswith("." + fmt):
                return daten, mime
        raise Fehler(404, "Not found")

    def lesezeichen(self, methode, handle):
        """Bookmarks of people are the bookmarks of Gramps Desktop; Gramps saves them when it closes the tree."""
        liste = self.db.get_bookmarks()
        if methode == "PUT":
            if not self.db.has_person_handle(handle):
                raise Fehler(404, "Object does not exist")
            if handle in liste.get():
                return
            liste.append(handle)
        else:
            if handle not in liste.get():
                raise Fehler(404, "Bookmark does not exist")
            liste.remove(handle)
        self.db.report_bm_change()
        if self.nach_lesezeichen:
            self.nach_lesezeichen()

    def bearbeite(self, methode, pfad, kopf, rumpf):
        """-> (status, json-objekt, zusatzkopf)"""
        u = urlparse(pfad)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path.rstrip("/") + "/"
        if p == "/api/token/" and methode == "POST":
            daten = _json(rumpf)
            if not isinstance(daten, dict) or not isinstance(daten.get("password"), str):
                raise Fehler(400, "Invalid JSON")
            if not secrets.compare_digest(daten["password"].encode(), self.passwort.encode()):
                raise Fehler(403, "Forbidden")
            klein = {k.lower(): v for k, v in kopf.items()}  # names of headers come in any case
            zugang, refresh = self.kopplungen.koppeln(klein.get("user-agent", ""), klein.get("x-device-id"))
            if self.nach_anmeldung:
                self.nach_anmeldung()
            return 200, {"access_token": zugang, "refresh_token": refresh}, {}
        if p == "/api/oidc/config/":
            return 200, {"enabled": False, "providers": []}, {}
        token = kopf.get("Authorization", "").removeprefix("Bearer ")
        if p == "/api/token/refresh/" and methode == "POST":
            # Like Gramps Web: the refresh token comes as bearer token. 401 = disconnected or expired; gwAnd then
            # shows the sign-in again.
            zugang = self.kopplungen.erneuern(token)
            if zugang is None:
                raise Fehler(401, "Token has expired or was disconnected")
            return 200, {"access_token": zugang}, {}
        if not self.kopplungen.zugang_gilt(token):
            raise Fehler(401, "Unauthorized")
        db = self.db
        if p == "/api/metadata/":  # only after sign-in, like Gramps Web: it names the tree and its size
            return 200, self.metadata(), {}
        if p == "/api/users/-/":
            return 200, {"email": None, "full_name": "", "name": "desktop", "role": 4, "tree": None,
                         "user_id": "gramps-desktop"}, {}
        if p == "/api/trees/-/config/":
            return 200, {}, {}
        if p == "/api/types/default/event_types/":
            return 200, EREIGNIS_TYPEN, {}
        # Lists with sorting and filters, and pages with everything around an object, as gwAnd 1.8 asks for them
        # (module listen). The older, narrower requests of gwAnd keep their answers below.
        import listen
        m = re.fullmatch(r"/api/types/default/([a-z_]+)/", p)
        if m and methode == "GET":
            return 200, listen.typen(m.group(1)), {}
        if p == "/api/search/" and methode == "GET":
            import suche
            if self.suchindex is None:
                self.suchindex = suche.Index()
            aus, gesamt = suche.suche(db, self.suchindex, q)
            return 200, aus, {"X-Total-Count": str(gesamt)}
        if p == "/api/tags/" and methode == "GET":
            aus = listen.schlagworte(db)
            return 200, aus, {"X-Total-Count": str(len(aus))}
        m = re.fullmatch(r"/api/(events|families|notes|citations)/(?:([0-9a-f]+)/)?", p)
        if m and methode == "GET" and ("extend" in q or '"function"' in q.get("rules", "")
                                       or (not m.group(2) and "sort" in q and m.group(1) in ("events", "families"))):
            if m.group(2):
                return 200, listen.eins(db, m.group(1), m.group(2), q), {}
            aus, gesamt = listen.liste(db, m.group(1), q)
            return 200, aus, {"X-Total-Count": str(gesamt)}
        if p == "/api/places/coordinates/" and methode == "GET":
            aus = orte_koordinaten(db)
            return 200, aus, {"X-Total-Count": str(len(aus))}
        m = re.fullmatch(r"/api/translations/([A-Za-z_-]+)/", p)
        if m and methode == "GET":
            return 200, uebersetzungen(m.group(1), q.get("strings", "[]")), {}
        if p == "/api/bookmarks/people/" and methode == "GET":
            return 200, list(db.get_bookmarks().get()), {}
        m = re.fullmatch(r"/api/bookmarks/people/([0-9a-f]+)/", p)
        if m and methode in ("PUT", "DELETE"):
            self.lesezeichen(methode, m.group(1))
            return 200, b"", {"Content-Type": "text/html; charset=utf-8"}  # empty, like Gramps Web
        m = re.fullmatch(r"/api/exporters/([a-z0-9]+)/file/", p)
        if m and methode == "POST":
            return 202, self.export_starten(m.group(1)), {}
        m = re.fullmatch(r"/api/tasks/([0-9a-f]+)/", p)
        if m and methode == "GET":
            return 200, self.aufgabe(m.group(1)), {}
        m = re.fullmatch(r"/api/exporters/([a-z0-9]+)/file/processed/([0-9a-f]+\.[a-z0-9]+)/", p)
        if m and methode == "GET":
            daten, mime = self.export_datei(m.group(1), m.group(2))
            return 200, daten, {"Content-Type": mime}
        if p == "/api/people/" and methode == "GET":
            aus, gesamt = personen_liste(db, q)
            return 200, aus, {"X-Total-Count": str(gesamt)}
        if p == "/api/events/" and methode == "GET":
            aus, gesamt = ereignisse_liste(db, q)
            return 200, aus, {"X-Total-Count": str(gesamt)}
        m = re.fullmatch(r"/api/people/([0-9a-f]+)/(timeline/)?", p)
        if m and methode == "GET":
            person = db.get_person_from_handle(m.group(1)) if db.has_person_handle(m.group(1)) else None
            if person is None:
                raise Fehler(404, "Not found")
            if m.group(2):
                aus = lebenslauf(db, person, q.get("locale"))
                return 200, aus, {"X-Total-Count": str(len(aus))}
            d = roh(person)
            if q.get("profile"):
                d["profile"] = person_profil_voll(db, person)
            if q.get("extend"):
                d["extended"] = person_erweitert(db, person, q["extend"])
            return 200, _schluessel(d, q.get("keys")), {}
        if p == "/api/families/" and methode == "GET":
            aus, gesamt = familien_liste(db, q)
            return 200, aus, {"X-Total-Count": str(gesamt)}
        m = re.fullmatch(r"/api/families/([0-9a-f]+)/", p)
        if m and methode == "GET":  # gwAnd holt eine Familie frisch, bevor es sie ändert
            if not db.has_family_handle(m.group(1)):
                raise Fehler(404, "Not found")
            familie = db.get_family_from_handle(m.group(1))
            d = roh(familie)
            if q.get("profile"):
                d["profile"] = familie_profil(db, familie)
            return 200, d, {}
        if p == "/api/desktop/proposals/" and methode == "GET":
            # Eigene Erweiterung (kein Gegenstück in Gramps Web): was noch in Gramps Desktop auf „Übernehmen“ wartet
            return 200, self.vorschlaege.wartende(db) if self.vorschlaege is not None else [], {}
        if p == "/api/desktop/lookat/" and methode == "GET":
            # Own extension: what the user of Gramps Desktop put on the list "look at this" for the phone
            return 200, self.zeigen.antwort(db) if self.zeigen is not None else {"version": 0, "items": []}, {}
        if p == "/api/media/" and methode == "GET":
            aus, gesamt = medien_liste(db, q)
            return 200, aus, {"X-Total-Count": str(gesamt)}
        m = re.fullmatch(r"/api/media/([0-9a-f]+)/(?:(file)|(?:cropped/(\d+)/(\d+)/(\d+)/(\d+)/)?thumbnail/(\d+))/", p)
        if m and methode == "GET":
            try:
                if m.group(2):
                    daten, mime = medien.datei(db, m.group(1))
                else:
                    rechteck = tuple(int(m.group(i)) for i in range(3, 7)) if m.group(3) else None
                    daten, mime = medien.vorschaubild(db, m.group(1), int(m.group(7)), rechteck,
                                                      q.get("square") == "true"), "image/jpeg"
            except medien.KeinBild:
                raise Fehler(404, "Not found")
            return 200, daten, {"Content-Type": mime, "Cache-Control": "private, max-age=3600"}
        m = re.fullmatch(r"/api/media/([0-9a-f]+)/", p)
        if m and methode == "GET":
            if not db.has_media_handle(m.group(1)):
                raise Fehler(404, "Not found")
            medium = db.get_media_from_handle(m.group(1))
            d = roh(medium)
            if q.get("profile"):
                d["profile"] = medium_profil(db, medium)
            return 200, d, {}
        m = re.fullmatch(r"/api/(places|sources|repositories|citations|notes)/(?:([0-9a-f]+)/)?", p)
        if m and methode == "GET":
            if m.group(2):
                return 200, nachschlag_eins(db, m.group(1), m.group(2), q), {}
            aus, gesamt = nachschlag_liste(db, m.group(1), q)
            return 200, aus, {"X-Total-Count": str(gesamt)}
        m = re.fullmatch(r"/api/relations/([0-9a-f]+)/([0-9a-f]+)/(all/)?", p)
        if m and methode == "GET":
            return 200, verwandtschaft(db, m.group(1), m.group(2), q, bool(m.group(3))), {}
        m = re.fullmatch(r"/api/events/([0-9a-f]+)/", p)
        if m and methode == "GET":
            if not db.has_event_handle(m.group(1)):
                raise Fehler(404, "Not found")
            return 200, roh(db.get_event_from_handle(m.group(1))), {}
        if self.vorschlaege is not None and methode in ("POST", "PUT", "DELETE"):
            try:
                if p == FOTO_WEG + "/" and methode == "POST":
                    # Own extension: a photo for a person in one step. With Gramps Web, gwAnd needs three requests
                    # for it; here the picture becomes one proposal.
                    if not q.get("person") or q.get("primary", "0") not in ("0", "1"):
                        raise Fehler(422, "person and primary=0|1 expected")
                    try:
                        vid = self.vorschlaege.foto_vorschlagen(db, q["person"], rumpf or b"", q.get("desc", ""),
                                                                q.get("primary") == "1")
                    except Unbekannt:
                        raise Fehler(404, "Object does not exist")
                    except ZuGross:
                        raise Fehler(413, "Request too large")
                    except KeinBild:
                        raise Fehler(415, _("This is not a JPEG picture that can be read"))
                    return 201, {"proposal": vid}, {}
                if p == "/api/objects/" and methode == "POST":
                    return 201, self.vorschlaege.objekte_anlegen(db, _json(rumpf)), {}
                m = re.fullmatch(r"/api/(people|events|families)/([0-9a-f]+)/", p)
                if m and methode == "PUT":
                    neu = _json(rumpf)
                    self.vorschlaege.aendern(db, m.group(1), m.group(2), neu)
                    return 200, neu, {}
                m = re.fullmatch(r"/api/(?:people|events|families|places)/([0-9a-f]+)/", p)
                if m and methode == "DELETE":
                    # gwAnd nimmt so neue Objekte zurück, wenn der zweite Schritt eines Vorgangs scheitert
                    self.vorschlaege.loeschen(m.group(1))
                    return 200, [], {}
            except Konflikt as e:
                raise Fehler(409, str(e))
            except Abgelehnt as e:
                raise Fehler(422, str(e))
        if methode in ("POST", "PUT", "DELETE"):
            raise Fehler(422, _("With Gramps Desktop, gwAnd cannot propose this yet"))
        raise Fehler(501, _("Not implemented yet: {request}").format(request=f"{methode} {u.path}"))

    def metadata(self):
        db = self.db
        return {
            "database": {"name": self.baumname, "type": "sqlite"},
            "default_person": db.get_default_handle(),
            "gramps": {"version": "desktop"},
            "gramps_webapi": {"schema": "3.26.0", "version": "3.26.0"},  # gwAnd prüft auf Version 3
            # features: woran gwAnd erkennt, was dieser Dienst kann. proposals = /api/desktop/proposals/ (eigene
            # Erweiterung); lookup = Orte, Quellen, Archive, Zitate und Notizen lesen wie bei Gramps Web;
            # relations = /api/relations/<h1>/<h2> und …/all; blog = Quellenliste nach Tag (HasTag), so liest
            # gwAnd die Blogbeiträge von Gramps Web (Quellen mit dem Tag „Blog“); bookmarks = gemerkte Personen
            # lesen und ändern (/api/bookmarks/people/…); export = /api/exporters/<gramps|ged|csv>/file;
            # lists = Ereignisse, Familien und Notizen als Listen mit Filtern und ihre Seiten (Modul listen);
            # search = /api/search/ (Modul suche); connections = Personenregeln DegreesOfSeparation (umkreis) und
            # RelationshipPathBetween (Regel von Gramps) für das Beziehungsdiagramm von gwAnd; lookat =
            # /api/desktop/lookat/ (eigene Erweiterung): Liste „Schau dir das an“ aus dem Gramplet; media_upload =
            # POST /api/desktop/media/ (eigene Erweiterung): Foto für eine Person als Vorschlag, höchstens
            # max_upload Bytes. timeline = was die Zeitleiste über den Baum fragt: alle Ereignisse mit keys,
            # Ereignisse nach Handle mit profile=self, eine Person mit keys und extend, Personenregeln
            # IsLessThanNthGeneration…Of, Ortsregel IsEnclosedBy; map = /api/places/coordinates/ und
            # /api/translations/<Sprache>. version = Fassung von Mobile Access
            "server": {"name": "api4gramps-desktop", "version": fassung(),
                       "features": ["proposals", "lookup", "relations", "blog", "bookmarks", "export", "lists",
                                    "search", "connections", "lookat", "media_upload", "timeline", "map"],
                       "max_upload": FOTO_MAX},
            "locale": {"lang": "de_DE", "language": "de"},
            "object_counts": {"people": db.get_number_of_people(), "events": db.get_number_of_events(),
                              "families": db.get_number_of_families(), "media": db.get_number_of_media(),
                              "places": db.get_number_of_places(), "sources": db.get_number_of_sources(),
                              "citations": db.get_number_of_citations(), "notes": db.get_number_of_notes(),
                              "repositories": db.get_number_of_repositories(), "tags": db.get_number_of_tags()},
        }
