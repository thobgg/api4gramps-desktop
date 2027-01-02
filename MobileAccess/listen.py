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
Lists of events, families and notes with filters and sorting, and their pages, as gwAnd 1.8 asks for them
(server feature "lists"). Own implementation after recorded answers of Gramps Web API 3.26.0; the filters are the
filter rules of Gramps itself (gramps.gen.filters.rules), named in the request as in Gramps Web.
"""
import importlib
import json

import gramps.gen.lib as glib
from gramps.gen.display.name import displayer as namen
from gramps.gen.display.place import displayer as orte
from gramps.gen.lib import EventType

import webapi
from webapi import Fehler, _art_text, _ereignis_titel, _schluessel, _seite, _sprache, datum_text, roh

GESCHLECHT = webapi.GESCHLECHT

# ── Profiles in the language of the request ─────────────────────────────────


def _teile(q):
    return {t for t in q.get("profile", "").split(",") if t}


def ereignis_profil(db, ev, loc, teile=()):
    """What Gramps Web calls the profile of an event; teile: "all", "participants", "references"."""
    if ev is None:
        return {}
    ort = orte.display_event(db, ev)
    d = {"date": datum_text(ev.get_date_object(), loc), "place": ort, "place_name": ort,
         "summary": _ereignis_titel(db, ev, loc), "type": _art_text(loc, ev.get_type())}
    alles = "all" in teile
    if alles or "details" in teile:
        zitate = [db.get_citation_from_handle(h) for h in ev.get_citation_list() if db.has_citation_handle(h)]
        d["citations"] = len(zitate)
        d["confidence"] = max((z.get_confidence_level() for z in zitate), default=0)
    if alles or "participants" in teile:
        d["participants"] = teilnehmer(db, ev, loc)
    if alles or "references" in teile:
        d["references"] = verweise(db, ev.handle, loc)
    return d


def _abstand(d, feld, ev, bezug, loc):
    """Adds the time from bezug (a date) to the event, as Gramps writes a span: "3 years, 2 months"."""
    datum = ev.get_date_object()
    if bezug is not None and not bezug.is_empty() and not datum.is_empty():
        d[feld] = (datum - bezug).format(precision=3, dlocale=loc)
    return d


def person_profil(db, person, loc, details=False):
    """details: birth and death also with the number of citations, the confidence and the age."""
    def holen(ref):
        return db.get_event_from_handle(ref.ref) if ref and db.has_event_handle(ref.ref) else None
    geburt = holen(person.get_birth_ref())

    def ereignis(ref):
        ev = holen(ref)
        if ev is None:
            return {}
        if not details:
            return ereignis_profil(db, ev, loc)
        return _abstand(ereignis_profil(db, ev, loc, ("details",)), "age", ev,
                        geburt.get_date_object() if geburt else None, loc)
    name = person.get_primary_name()
    return {"addresses": [], "birth": ereignis(person.get_birth_ref()), "death": ereignis(person.get_death_ref()),
            "gramps_id": person.gramps_id, "handle": person.handle, "name_display": namen.display(person),
            "name_given": name.get_first_name(), "name_suffix": name.get_suffix(), "name_surname": name.get_surname(),
            "sex": GESCHLECHT.get(person.get_gender(), "U")}


def familie_profil(db, fam, loc, teile=()):
    alles = "all" in teile

    def person(h):
        return person_profil(db, db.get_person_from_handle(h), loc, alles) if h and db.has_person_handle(h) else {}
    ereignisse = [db.get_event_from_handle(r.ref) for r in fam.get_event_ref_list() if db.has_event_handle(r.ref)]
    # "span" counts from the (first) marriage; a family without one gets none, as in Gramps Web
    beginn = next((e.get_date_object() for e in ereignisse if e.get_type() == EventType.MARRIAGE), None)

    def ereignis(e):
        if not alles:
            return ereignis_profil(db, e, loc)
        return _abstand(ereignis_profil(db, e, loc, ("details",)), "span", e, beginn, loc)

    def erstes(art):
        return next((ereignis(e) for e in ereignisse if e.get_type() == art), {})
    vater, mutter = fam.get_father_handle(), fam.get_mother_handle()
    haupt = next((db.get_person_from_handle(h) for h in (vater, mutter) if h and db.has_person_handle(h)), None)
    d = {"children": [person(r.ref) for r in fam.get_child_ref_list()],
         "divorce": erstes(EventType.DIVORCE),
         "family_surname": haupt.get_primary_name().get_surname() if haupt else "",
         "father": person(vater), "gramps_id": fam.gramps_id, "handle": fam.handle,
         "marriage": erstes(EventType.MARRIAGE), "mother": person(mutter),
         "relationship": _art_text(loc, fam.get_relationship())}
    if alles:
        d["events"] = [ereignis(e) for e in ereignisse]
    if (alles and "ohne_verweise" not in teile) or "references" in teile:
        d["references"] = verweise(db, fam.handle, loc)
    return d


def person_profil_voll(db, person, loc):
    """The profile of a person with events and families, as the search of Gramps Web gives it with profile=all."""
    d = person_profil(db, person, loc, True)
    ref = person.get_birth_ref()
    geburt = db.get_event_from_handle(ref.ref).get_date_object() if ref and db.has_event_handle(ref.ref) else None
    d["events"] = []
    for r in person.get_event_ref_list():
        if db.has_event_handle(r.ref):
            ev = db.get_event_from_handle(r.ref)
            e = _abstand(ereignis_profil(db, ev, loc, ("details",)), "age", ev, geburt, loc)
            e.setdefault("age", loc.translation.sgettext("unknown"))
            e["role"] = _art_text(loc, r.get_role())
            d["events"].append(e)

    def familie(h):
        return familie_profil(db, db.get_family_from_handle(h), loc, ("all", "ohne_verweise"))
    eltern = [h for h in person.get_parent_family_handle_list() if db.has_family_handle(h)]
    d["families"] = [familie(h) for h in person.get_family_handle_list() if db.has_family_handle(h)]
    d["primary_parent_family"] = familie(eltern[0]) if eltern else {}
    d["other_parent_families"] = [familie(h) for h in eltern[1:]]
    return d


def teilnehmer(db, ev, loc):
    """People and families that take part in the event, each with the role in the language of the request."""
    leute, familien = [], []
    for klasse, h in db.find_backlink_handles(ev.handle, ["Person", "Family"]):
        if klasse == "Person" and db.has_person_handle(h):
            p = db.get_person_from_handle(h)
            for ref in p.get_event_ref_list():
                if ref.ref == ev.handle:
                    leute.append({"person": person_profil(db, p, loc), "role": _art_text(loc, ref.get_role())})
        elif klasse == "Family" and db.has_family_handle(h):
            f = db.get_family_from_handle(h)
            for ref in f.get_event_ref_list():
                if ref.ref == ev.handle:
                    familien.append({"family": familie_profil(db, f, loc), "role": _art_text(loc, ref.get_role())})
    return {"families": familien, "people": leute}


def verweise(db, handle, loc):
    """Who refers to this object, grouped by kind like Gramps Web, each entry as its profile."""
    aus = {}
    for klasse, h in db.find_backlink_handles(handle):
        art = klasse.lower()
        if klasse == "Person" and db.has_person_handle(h):
            eintrag = person_profil(db, db.get_person_from_handle(h), loc)
        elif klasse == "Family" and db.has_family_handle(h):
            eintrag = familie_profil(db, db.get_family_from_handle(h), loc)
        elif klasse == "Event" and db.has_event_handle(h):
            eintrag = ereignis_profil(db, db.get_event_from_handle(h), loc)
        elif klasse == "Place" and db.has_place_handle(h):
            eintrag = webapi.ort_profil(db, db.get_place_from_handle(h), loc)
        elif klasse == "Citation" and db.has_citation_handle(h):
            eintrag = webapi.zitat_profil(db, db.get_citation_from_handle(h), loc)
        elif klasse == "Media" and db.has_media_handle(h):
            m = db.get_media_from_handle(h)
            eintrag = {"date": datum_text(m.get_date_object(), loc), "gramps_id": m.gramps_id}
        else:  # sources and repositories that refer to the object are not listed by Gramps Web either
            continue
        aus.setdefault(art, []).append(eintrag)
    return aus


# ── "extended": the objects an object refers to ─────────────────────────────

def _holen(db, art, handles):
    hat, hole = getattr(db, f"has_{art}_handle"), getattr(db, f"get_{art}_from_handle")
    return [roh(hole(h)) for h in handles if h and hat(h)]


def erweitert(db, obj, extend):
    """extend=all or a list of fields (tag_list, note_list ...) -> the entry "extended" as in Gramps Web."""
    def einer(art, h):
        gefunden = _holen(db, art, [h])
        return gefunden[0] if gefunden else {}
    teile = {}
    if hasattr(obj, "get_citation_list") and not isinstance(obj, (glib.Citation, glib.Source)):
        teile["citation_list"] = ("citations", lambda: _holen(db, "citation", obj.get_citation_list()))
    if hasattr(obj, "get_media_list"):
        teile["media_list"] = ("media", lambda: _holen(db, "media", [m.ref for m in obj.get_media_list()]))
    if hasattr(obj, "get_note_list"):
        teile["note_list"] = ("notes", lambda: _holen(db, "note", obj.get_note_list()))
    if hasattr(obj, "get_tag_list"):
        teile["tag_list"] = ("tags", lambda: _holen(db, "tag", obj.get_tag_list()))
    if isinstance(obj, glib.Event):
        teile["place"] = ("place", lambda: einer("place", obj.get_place_handle()))
    if isinstance(obj, glib.Citation):
        def quelle():  # the source comes with what it refers to itself
            h = obj.get_reference_handle()
            if not h or not db.has_source_handle(h):
                return {}
            q = db.get_source_from_handle(h)
            return dict(roh(q), extended=erweitert(db, q, "all"))
        teile["source_handle"] = ("source", quelle)
    if isinstance(obj, glib.Source):
        teile["reporef_list"] = ("repositories", lambda: _holen(db, "repository", [r.ref for r in obj.get_reporef_list()]))
    if isinstance(obj, glib.Family):
        teile["child_ref_list"] = ("children", lambda: _holen(db, "person", [r.ref for r in obj.get_child_ref_list()]))
        teile["event_ref_list"] = ("events", lambda: _holen(db, "event", [r.ref for r in obj.get_event_ref_list()]))
        teile["father_handle"] = ("father", lambda: einer("person", obj.get_father_handle()))
        teile["mother_handle"] = ("mother", lambda: einer("person", obj.get_mother_handle()))
    gewuenscht = extend.split(",")
    return {name: hole() for feld, (name, hole) in sorted(teile.items(), key=lambda t: t[1][0])
            if "all" in gewuenscht or feld in gewuenscht}


# ── Filters: the rules of Gramps, named as in Gramps Web ────────────────────

_KLASSEN = {"events": ("Event", "event"), "families": ("Family", "family"), "notes": ("Note", "note"),
            "citations": ("Citation", "citation"), "places": ("Place", "place")}


def _regel(art, eintrag):
    name, werte = eintrag.get("name"), eintrag.get("values", [])
    modul = importlib.import_module("gramps.gen.filters.rules." + _KLASSEN[art][1])
    klasse = getattr(modul, name, None) if isinstance(name, str) and name.isidentifier() else None
    if klasse is None or not hasattr(klasse, "labels"):
        raise Fehler(404, "Not Found")  # the statuses are those of Gramps Web
    if not isinstance(werte, list) or len(werte) != len(klasse.labels):
        raise Fehler(422, f"Rule {name} could not be evaluated")
    if art == "events" and name == "HasData":
        from gramps.gen.datehandler._dateparser import DateParser

        class HasData(klasse):  # the date comes in English ("between 1800 and 1850"), whatever language Gramps runs in
            def prepare(self, db, user):
                super().prepare(db, user)
                if self.list[1]:
                    self.date = DateParser().parse(self.list[1])
        klasse = HasData
    return klasse([str(w) for w in werte], use_regex=bool(eintrag.get("regex")))


def gefiltert(db, art, rules):
    """rules = {"function": "and"|"or"|"one", "invert": bool, "rules": [{"name", "values", "regex"}]} -> handles."""
    from gramps.gen.filters import GenericFilterFactory
    try:
        r = json.loads(rules)
        eintraege = r["rules"]
        if not isinstance(eintraege, list) or not all(isinstance(e, dict) for e in eintraege):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise Fehler(400, "Error decoding JSON")
    filt = GenericFilterFactory(_KLASSEN[art][0])()
    filt.set_logical_op(r.get("function") if r.get("function") in ("and", "or", "one") else "and")
    filt.set_invert(bool(r.get("invert")))
    for e in eintraege:
        filt.add_rule(_regel(art, e))
    return filt.apply(db)


# ── Lists ───────────────────────────────────────────────────────────────────

def _form(db, art, obj, q, loc, einzeln):
    d = roh(obj)
    teile = _teile(q)
    if teile:
        if art == "events":
            d["profile"] = ereignis_profil(db, obj, loc, teile)
        elif art == "families":
            d["profile"] = familie_profil(db, obj, loc, teile)
        elif art == "citations":
            d["profile"] = webapi.zitat_profil(db, obj, loc)
            if "all" in teile or "references" in teile:
                d["profile"]["references"] = verweise(db, obj.handle, loc)
        elif "all" in teile or "references" in teile:
            d["profile"] = {"references": verweise(db, obj.handle, loc)}
    if q.get("extend"):
        d["extended"] = erweitert(db, obj, q["extend"])
    return _schluessel(d, q.get("keys"))


def _sortierschluessel(db, art, feld, loc):
    text = loc.sort_key
    if feld == "gramps_id":
        return lambda o: text(o.gramps_id)
    if feld == "change":
        return lambda o: o.change
    if feld == "type":
        return lambda o: text(_art_text(loc, o.get_type()))
    if art == "events" and feld == "date":
        return lambda o: o.get_date_object().get_sort_value()
    if art == "events" and feld == "place":
        return lambda o: text(orte.display_event(db, o))
    if art == "families" and feld == "surname":
        def nachname(fam):  # surname and given name of the main person (father, else mother), written together
            haupt = next((db.get_person_from_handle(h) for h in (fam.get_father_handle(), fam.get_mother_handle())
                          if h and db.has_person_handle(h)), None)
            name = haupt.get_primary_name() if haupt else None
            return text(name.get_surname() + name.get_first_name()) if name else text("")
        return nachname
    if art == "notes" and feld == "text":
        return lambda o: text(o.get())
    return None


def liste(db, art, q):
    mehr = art
    ein = _KLASSEN[art][1]
    hole = getattr(db, f"get_{ein}_from_handle")
    loc = _sprache(q.get("locale"))
    if "rules" in q:
        objekte = [hole(h) for h in gefiltert(db, art, q["rules"])]
    else:
        objekte = list(getattr(db, f"iter_{mehr}")())
    # Like Gramps Web: without "sort" by Gramps ID; with it, objects with the same value stay in the order of
    # their handles
    sortierung = q.get("sort", "")
    schluessel = _sortierschluessel(db, art, sortierung.lstrip("-"), loc)
    if sortierung and not schluessel:
        raise Fehler(422, "Unprocessable Entity")
    if schluessel:
        objekte.sort(key=lambda o: o.handle)
        objekte.sort(key=schluessel, reverse=sortierung.startswith("-"))
    else:
        objekte.sort(key=lambda o: o.gramps_id)
    gesamt = len(objekte)
    seite, groesse = _seite(q, gesamt)
    return [_form(db, art, o, q, loc, False) for o in objekte[(seite - 1) * groesse: seite * groesse]], gesamt


def eins(db, art, handle, q):
    ein = _KLASSEN[art][1]
    if not getattr(db, f"has_{ein}_handle")(handle):
        raise Fehler(404, "Not found")
    return _form(db, art, getattr(db, f"get_{ein}_from_handle")(handle), q, _sprache(q.get("locale")), True)


def schlagworte(db):
    return [roh(t) for t in db.iter_tags()]


_TYPEN = {"event_types": "EventType", "note_types": "NoteType", "family_relation_types": "FamilyRelType"}


def typen(name):
    """The base names of a type of Gramps in English, as Gramps Web lists them under /api/types/default/<name>."""
    if name not in _TYPEN:
        raise Fehler(404, "Not found")
    klasse = getattr(glib, _TYPEN[name])
    return [klasse(i).xml_str() for i, _lokal, _englisch in klasse._DATAMAP if i != klasse._CUSTOM]
