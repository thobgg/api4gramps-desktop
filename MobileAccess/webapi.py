"""
Prototyp: beantwortet die Abfragen, die gwAnd bis zum Profil einer Person stellt, direkt aus einem Gramps-Baum.

Nur Gramps-Bibliothek und Python-Standardbibliothek. Eigene Umsetzung; Antwortformat nach aufgezeichneten Antworten
der Gramps Web API 3.26.0 (keine Codeübernahme aus gramps-web-api, AGPL).
Alle Funktionen hier erwarten, im Thread des Baums aufgerufen zu werden (sqlite3 prüft den Thread).
"""
import json
import re
import secrets
from urllib.parse import parse_qs, urlparse

import gramps.gen.lib as glib
from gramps.gen.display.name import displayer as namen
from gramps.gen.display.place import displayer as orte
from gramps.gen.lib.json_utils import object_to_dict
from gramps.gen.lib import EventType, Person
from gramps.gen.utils.place import conv_lat_lon

from kopplungen import Kopplungen
from vorschlaege import Abgelehnt, Konflikt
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
        return d
    if isinstance(x, list):
        return [_api_form(v) for v in x]
    return x


def roh(obj):
    return _api_form(object_to_dict(obj))


def datum_text(dateobj):
    """Datum wie in der API: 'JJJJ-MM-TT', fehlende Teile weggelassen; leer bei leerem Datum."""
    if dateobj is None or dateobj.is_empty():
        return ""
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


def person_erweitert(db, person):
    def liste(get, handles):
        return [roh(get(h)) for h in handles]
    eltern = person.get_parent_family_handle_list()
    return {
        "citations": liste(db.get_citation_from_handle, person.get_citation_list()),
        "events": liste(db.get_event_from_handle, [r.ref for r in person.get_event_ref_list()]),
        "families": liste(db.get_family_from_handle, person.get_family_handle_list()),
        "media": liste(db.get_media_from_handle, [r.ref for r in person.get_media_list()]),
        "notes": liste(db.get_note_from_handle, person.get_note_list()),
        "parent_families": liste(db.get_family_from_handle, eltern),
        "people": liste(db.get_person_from_handle, [r.ref for r in person.get_person_ref_list()]),
        "primary_parent_family": roh(db.get_family_from_handle(eltern[0])) if eltern else {},
        "tags": liste(db.get_tag_from_handle, person.get_tag_list()),
    }


# ── Lebenslauf (eigene, vereinfachte Fassung: eigene Ereignisse, Familienereignisse, Partner und Kinder) ──

def _koord(ort):
    """Gramps speichert z. B. 'N52.6226'; die API liefert Dezimalgrad als Zahl."""
    lat, lon = conv_lat_lon(ort.get_latitude(), ort.get_longitude(), "D.D8")
    return (float(lat), float(lon)) if lat and lon else (None, None)


def lebenslauf(db, person):
    geburt, _ = _geburt_tod(db, person)
    bezug = geburt.get_date_object() if geburt else None

    def eintrag(ev, rolle, label, wer):
        d = ev.get_date_object()
        ort = db.get_place_from_handle(ev.get_place_handle()) if ev.get_place_handle() else None
        return {
            "age": (d - bezug).format(precision=3) if bezug and not bezug.is_empty() and not d.is_empty() else "",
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
    liste = [eintrag(db.get_event_from_handle(r.ref), r.get_role().xml_str(), str(db.get_event_from_handle(r.ref).get_type()), selbst)
             for r in person.get_event_ref_list()]
    for fh in person.get_family_handle_list():
        fam = db.get_family_from_handle(fh)
        for r in fam.get_event_ref_list():
            ev = db.get_event_from_handle(r.ref)
            liste.append(eintrag(ev, "Family", str(ev.get_type()), selbst))
        partner_h = fam.get_mother_handle() if fam.get_father_handle() == person.handle else fam.get_father_handle()
        for h, rolle in [(partner_h, "spouse")] + [(c.ref, "child") for c in fam.get_child_ref_list()]:
            if not h:
                continue
            p = db.get_person_from_handle(h)
            g, t = _geburt_tod(db, p)
            wer = dict(person_profil_kurz(db, p), relationship=rolle)
            for ev in (g, t):
                if ev:
                    liste.append(eintrag(ev, "Primary", f"{ev.get_type()} ({rolle})", wer))
    liste = [e for e in liste if e["date"]] + [e for e in liste if not e["date"]]
    liste.sort(key=lambda e: e["_sort"] or 10**9)
    for e in liste:
        e.pop("_sort")
    return liste


# ── Listen ─────────────────────────────────────────────────────────────────

def _handles_aus_regeln(regeln):
    """Versteht nur die Regel, die gwAnd zum Nachladen benutzt: MatchesQuery 'handle in [...]'."""
    r = json.loads(regeln)
    for regel in r.get("rules", []):
        if regel.get("name") == "MatchesQuery":
            return re.findall(r'"([0-9a-f]+)"', regel["values"][0])
    raise Fehler(400, _("This filter is not supported yet"))


def _schluessel(d, keys):
    if not keys:
        return d
    erlaubt = keys.split(",")
    return {k: v for k, v in d.items() if k in erlaubt}


def personen_liste(db, q):
    if "rules" in q:
        personen = [db.get_person_from_handle(h) for h in _handles_aus_regeln(q["rules"]) if db.has_person_handle(h)]
    else:
        personen = list(db.iter_people())
    sortierung = q.get("sort", "")
    if sortierung == "-change":
        personen.sort(key=lambda p: -p.change)
    elif sortierung == "name":
        personen.sort(key=lambda p: namen.sort_string(p.get_primary_name()))
    gesamt = len(personen)
    seite, groesse = int(q.get("page", 1)), int(q.get("pagesize", 0) or gesamt or 1)
    personen = personen[(seite - 1) * groesse: seite * groesse]
    aus = []
    for p in personen:
        d = roh(p)
        if q.get("profile"):
            d["profile"] = person_profil_kurz(db, p)
        aus.append(_schluessel(d, q.get("keys")))
    return aus, gesamt


def ereignisse_liste(db, q):
    """Jahrestage: dates='*/M/*' -> alle Ereignisse in Monat M."""
    m = re.fullmatch(r"\*/(\d+)/\*", q.get("dates", ""))
    evs = list(db.iter_events())
    if m:
        monat = int(m.group(1))
        evs = [e for e in evs if e.get_date_object().is_valid() and e.get_date_object().get_month() == monat]
    aus = []
    for e in evs:
        d = roh(e)
        if q.get("profile"):
            d["profile"] = dict(_ereignis_kurz(db, e, None, True), participants={"people": [], "families": []},
                                references={})
        aus.append(_schluessel(d, q.get("keys")))
    return aus, len(aus)


# ── Verteiler ──────────────────────────────────────────────────────────────

EREIGNIS_TYPEN = [EventType(i).xml_str() for i, _, _ in EventType._DATAMAP]


class Dienst:
    def __init__(self, db, passwort, baumname, vorschlaege=None, kopplungen=None):
        self.db, self.passwort, self.baumname = db, passwort, baumname
        # Paired phones (access and refresh tokens); without a folder only in memory
        self.kopplungen = kopplungen if kopplungen is not None else Kopplungen()
        # Aufruf nach jeder erfolgreichen Anmeldung: das Gramplet tauscht dann den Code (Einmal-Code fürs Koppeln)
        self.nach_anmeldung = None
        self.vorschlaege = vorschlaege

    def bearbeite(self, methode, pfad, kopf, rumpf):
        """-> (status, json-objekt, zusatzkopf)"""
        u = urlparse(pfad)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path.rstrip("/") + "/"
        if p == "/api/token/" and methode == "POST":
            daten = json.loads(rumpf or b"{}")
            if not secrets.compare_digest(daten.get("password", ""), self.passwort):
                raise Fehler(403, "Forbidden")
            zugang, refresh = self.kopplungen.koppeln(kopf.get("User-Agent", ""))
            if self.nach_anmeldung:
                self.nach_anmeldung()
            return 200, {"access_token": zugang, "refresh_token": refresh}, {}
        if p == "/api/oidc/config/":
            return 200, {"enabled": False, "providers": []}, {}
        if p == "/api/metadata/":
            return 200, self.metadata(), {}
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
        if p == "/api/users/-/":
            return 200, {"email": None, "full_name": "", "name": "desktop", "role": 4, "tree": None,
                         "user_id": "gramps-desktop"}, {}
        if p == "/api/trees/-/config/":
            return 200, {}, {}
        if p == "/api/types/default/event_types/":
            return 200, EREIGNIS_TYPEN, {}
        if p == "/api/bookmarks/people/":
            return 200, list(db.get_bookmarks().get()), {}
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
                aus = lebenslauf(db, person)
                return 200, aus, {"X-Total-Count": str(len(aus))}
            d = roh(person)
            if q.get("profile"):
                d["profile"] = person_profil_voll(db, person)
            if q.get("extend"):
                d["extended"] = person_erweitert(db, person)
            return 200, d, {}
        m = re.fullmatch(r"/api/events/([0-9a-f]+)/", p)
        if m and methode == "GET":
            if not db.has_event_handle(m.group(1)):
                raise Fehler(404, "Not found")
            return 200, roh(db.get_event_from_handle(m.group(1))), {}
        if self.vorschlaege is not None and methode in ("POST", "PUT"):
            try:
                if p == "/api/objects/" and methode == "POST":
                    return 201, self.vorschlaege.objekte_anlegen(json.loads(rumpf)), {}
                m = re.fullmatch(r"/api/(people|events|families)/([0-9a-f]+)/", p)
                if m and methode == "PUT":
                    neu = json.loads(rumpf)
                    self.vorschlaege.aendern(db, m.group(1), m.group(2), neu)
                    return 200, neu, {}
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
            "server": {"name": "api4gramps-desktop"},
            "locale": {"lang": "de_DE", "language": "de"},
            "object_counts": {"people": db.get_number_of_people(), "events": db.get_number_of_events(),
                              "families": db.get_number_of_families(), "media": db.get_number_of_media(),
                              "places": db.get_number_of_places(), "sources": db.get_number_of_sources(),
                              "citations": db.get_number_of_citations(), "notes": db.get_number_of_notes(),
                              "repositories": db.get_number_of_repositories(), "tags": db.get_number_of_tags()},
        }
