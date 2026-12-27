"""
Vorschlagsliste: Schreibwünsche von gwAnd werden nicht sofort in den Baum geschrieben, sondern als Vorschlag
gesammelt. Erst „Übernehmen“ in Gramps Desktop schreibt, in EINER Gramps-Transaktion (Bearbeiten › Rückgängig).

Prototyp-Umfang: neues Ereignis an einer Person (gwAnd: POST /api/objects/ mit Event, danach PUT /api/people/<h>,
das nur den Ereignisverweis anhängt). Alles andere wird abgelehnt: „unterwegs nur hinzufügen“.
"""
import json
import os
import time
import uuid

from gramps.gen.db import DbTxn
from gramps.gen.datehandler import displayer as datumsanzeige
from gramps.gen.display.name import displayer as namen
from gramps.gen.lib import Date, Event, EventRef, EventRoleType, EventType

from uebersetzung import _


class Abgelehnt(Exception):
    pass


def _typ(text, cls):
    t = cls()
    t.set_from_xml_str(text)
    return t


def _datum(d):
    """Datum aus dem JSON von gwAnd als Gramps-Date, oder None."""
    if not d or not d.get("dateval"):
        return None
    datum = Date()
    datum.set(quality=d.get("quality", 0), modifier=d.get("modifier", 0), calendar=d.get("calendar", 0),
              value=tuple(d["dateval"]), text=d.get("text") or None)
    return datum


def einsortieren(db, person, ref, ev):
    """
    Neuen Ereignisverweis nach Datum einsortieren: vor das erste vorhandene Ereignis mit späterem Datum
    (Sortierwert wie im Gramps-Werkzeug „Ereignisse sortieren“). Die übrige Reihenfolge bleibt, Ereignisse ohne
    Datum werden übersprungen; ein neues Ereignis ohne Datum kommt ans Ende. Die gewählten Geburts- und
    Todesverweise bleiben dieselben, nur ihre Indizes werden nachgezogen.
    """
    refs = person.get_event_ref_list()
    geburt, tod = person.get_birth_ref(), person.get_death_ref()
    neu_wert = ev.get_date_object().get_sort_value()
    pos = len(refs)
    if neu_wert:
        for i, r in enumerate(refs):
            alt = db.get_event_from_handle(r.ref)
            wert = alt.get_date_object().get_sort_value() if alt else 0
            if wert and wert > neu_wert:
                pos = i
                break
    refs.insert(pos, ref)
    person.set_event_ref_list(refs)
    person.birth_ref_index = next((i for i, r in enumerate(refs) if r is geburt), -1)
    person.death_ref_index = next((i for i, r in enumerate(refs) if r is tod), -1)
    if ref.get_role().is_primary():
        if ev.get_type().is_birth() and geburt is None:
            person.birth_ref_index = pos
        if ev.get_type().is_death() and tod is None:
            person.death_ref_index = pos


class Vorschlaege:
    def __init__(self, ablage):
        """ablage: JSON-Datei; Vorschläge überstehen einen Neustart von Gramps."""
        self.ablage = ablage
        self.offen_objekte = {}  # Handle -> Objekt-JSON aus POST, wartet auf das zugehörige PUT
        self.liste = json.load(open(ablage, encoding="utf-8")) if os.path.exists(ablage) else []
        self.beobachter = []

    def _speichern(self):
        tmp = self.ablage + ".neu"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.liste, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.ablage)
        for b in self.beobachter:
            b()

    # ── von gwAnd ────────────────────────────────────────────────────────
    def objekte_anlegen(self, objekte):
        aus = []
        for o in objekte:
            if o.get("_class") != "Event":
                raise Abgelehnt(_("With Gramps Desktop, gwAnd can only propose events so far, not {kind}").format(
                    kind=o.get("_class")))
            self.offen_objekte[o["handle"]] = o
            aus.append({"type": "add", "handle": o["handle"], "_class": "Event", "new": {"gramps_id": ""}})
        return aus

    def person_aendern(self, db, handle, neu):
        person = db.get_person_from_handle(handle)
        if person is None:
            raise Abgelehnt(_("Person not found"))
        alt_refs = [r.ref for r in person.get_event_ref_list()]
        neu_refs = [r["ref"] for r in neu.get("event_ref_list", [])]
        if neu_refs[: len(alt_refs)] != alt_refs:
            raise Abgelehnt(_("With Gramps Desktop only adding works: existing events are not changed or removed"))
        dazu = neu_refs[len(alt_refs):]
        if not dazu or any(h not in self.offen_objekte for h in dazu):
            raise Abgelehnt(_("With Gramps Desktop only adding works: this change is not supported"))
        for h in dazu:
            ev = self.offen_objekte.pop(h)
            rolle = next(r.get("role", "Primary") for r in neu["event_ref_list"] if r["ref"] == h)
            self.liste.append({
                "id": uuid.uuid4().hex,
                "zeit": time.strftime("%Y-%m-%d %H:%M"),
                "art": "ereignis_an_person",
                "person": handle,
                "person_name": namen.display(person),
                "person_stand": person.change,
                "ereignis": ev,
                "rolle": rolle,
            })
        self._speichern()

    # ── in Gramps Desktop ────────────────────────────────────────────────
    @staticmethod
    def beschreibung(v):
        """Ereignisart und Datum so, wie Gramps sie in seiner eingestellten Sprache anzeigt."""
        e = v["ereignis"]
        art = str(_typ(e.get("type", "Unknown"), EventType))
        datum = _datum(e.get("date"))
        datum_text = datumsanzeige.display(datum) if datum and not datum.is_empty() else _("without date")
        text = f' "{e["description"]}"' if e.get("description") else ""
        return f"{v['person_name']}: {art} {datum_text}{text}"

    def uebernehmen(self, db, vid):
        v = next(x for x in self.liste if x["id"] == vid)
        person = db.get_person_from_handle(v["person"])
        if person is None:
            raise Abgelehnt(_("The person no longer exists in the tree"))
        e = v["ereignis"]
        ev = Event()
        ev.set_handle(e["handle"])  # Handle von gwAnd, damit das Handy es wiedererkennt
        ev.set_type(_typ(e.get("type", "Unknown"), EventType))
        ev.set_description(e.get("description", ""))
        datum = _datum(e.get("date"))
        if datum:
            ev.set_date_object(datum)
        if e.get("place"):
            if db.get_place_from_handle(e["place"]) is None:
                raise Abgelehnt(_("The place of the proposal is missing in the tree"))
            ev.set_place_handle(e["place"])
        ref = EventRef()
        ref.set_reference_handle(ev.get_handle())
        ref.set_role(_typ(v["rolle"], EventRoleType))
        with DbTxn(f"gwAnd: {self.beschreibung(v)}", db) as trans:
            db.add_event(ev, trans)
            einsortieren(db, person, ref, ev)
            db.commit_person(person, trans)
        self.liste.remove(v)
        self._speichern()
        return ev.gramps_id

    def verwerfen(self, vid):
        self.liste = [x for x in self.liste if x["id"] != vid]
        self._speichern()
