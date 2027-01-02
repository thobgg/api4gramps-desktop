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
Vorschläge: Schreibwünsche von gwAnd werden nicht sofort in den Baum geschrieben, sondern gesammelt. Erst
„Übernehmen“ in Gramps Desktop schreibt, in EINER Gramps-Transaktion (Bearbeiten › Rückgängig).

Grundsätze (keine Datenverluste, alles nachvollziehbar):
- Ein Vorschlag speichert nicht den ganzen Datensatz, sondern je geändertem Feld den alten und den neuen Wert
  ("setzen") oder die angehängten Einträge einer Liste ("anhaengen"). Felder, die gwAnd nicht geändert hat, bleiben
  beim Übernehmen unberührt, auch wenn sie in Gramps inzwischen anders sind.
- "setzen" wird nur übernommen, wenn das Feld in Gramps noch den alten Wert hat; sonst Konflikt, nichts wird
  geschrieben (optimistische Nebenläufigkeitskontrolle). "anhaengen" verträgt sich mit anderen Änderungen.
- gwAnd muss vom aktuellen Stand ausgehen: Stimmt "change" im gesendeten Datensatz nicht mit Gramps überein, wird
  der Wunsch abgelehnt (neu laden).
- Gespeichert wird im Datenordner von Gramps (nicht im Plugin-Ordner, der beim Aktualisieren ersetzt wird), je
  Stammbaum, atomar und mit fsync. gwAnd bekommt erst danach eine Bestätigung.
- Nichts wird gelöscht: Verwerfen markiert nur. Übernehmen und Zurückholen schreiben den Stand vorher und nachher
  in ein Protokoll (protokoll.jsonl, nur anhängen); daraus lässt sich ein Vorschlag auch nach einem Neustart von
  Gramps zurückholen, wenn die Objekte seitdem nicht geändert wurden.
"""
import json
import os
import shutil
import time
import uuid

from gramps.gen.const import USER_DATA
from gramps.gen.datehandler import displayer as datumsanzeige
from gramps.gen.db import DbTxn
from gramps.gen.display.name import displayer as namen
from gramps.gen.lib import Media, MediaRef
from gramps.gen.lib.json_utils import data_to_object, object_to_dict
from gramps.gen.utils.id import create_id

from rueckweg import gleich, schema_von, vollstaendig_umkehrbar, zurueck
from uebersetzung import _

# Was gwAnd derzeit vorschlagen darf: Klasse -> Feld -> erlaubte Arten. Alles andere lehnt das Gramplet ab.
# Stufe 1: Änderungen an EINER Person und an Ereignissen, die nur sie betreffen (Name, Geschlecht, Ereignisse
# anlegen, ändern, verschieben, Alter am Verweis).
# Stufe 2: neue Personen, Familien und Orte (nur Name); an Familien: Elternteil eintragen oder lösen, Kinder anhängen,
# lösen, umordnen, Familienereignis anhängen. Geteilte Ereignisse, Löschen, Zusammenführen: später.
ERLAUBT = {
    "Person": {"event_ref_list": {"anhaengen", "setzen"}, "birth_ref_index": {"setzen"},
               "death_ref_index": {"setzen"}, "primary_name": {"setzen"}, "gender": {"setzen"}},
    "Event": {"type": {"setzen"}, "date": {"setzen"}, "place": {"setzen"}, "description": {"setzen"}},
    "Family": {"father_handle": {"setzen"}, "mother_handle": {"setzen"}, "child_ref_list": {"anhaengen", "setzen"},
               "event_ref_list": {"anhaengen"}},
}
UNSICHTBAR = {"birth_ref_index", "death_ref_index"}  # ergeben sich aus der Liste der Ereignisse
NEU_ERLAUBT = {"Event", "Person", "Family", "Place"}
REIHENFOLGE = ["Media", "Place", "Event", "Person", "Family"]  # beim Anlegen; ein Objekt verweist nur auf frühere
# Photos from gwAnd (foto_vorschlagen): the picture waits as a file next to the proposals and reaches the media
# folder of the tree only with "Accept".
FOTO_MAX = 4 * 1024 * 1024  # bytes of one picture; gwAnd makes pictures smaller than this before sending
FOTOS_HOECHSTENS = 20       # waiting pictures, so that a paired phone cannot fill the disk; as many discarded are kept
FOTO_ORDNER = "gwAnd"       # folder inside the media folder of the tree for accepted pictures
FOTO_TEXT_MAX = 500         # characters of the description
ART_ZU_KLASSE = {"people": "Person", "events": "Event", "families": "Family", "places": "Place"}
AENDERBAR = {"people", "events", "families"}
OFFEN_FRIST = 3600  # Sekunden: ein neues Ereignis oder ein neuer Ort, den danach kein Vorschlag verwendet, verfällt
ELTERN = (("father_handle", True), ("mother_handle", False))
NUR_LESEN = {"change", "handle", "profile", "extended", "backlinks"}


class Abgelehnt(Exception):
    pass


class Konflikt(Exception):
    pass


class Unbekannt(Exception):
    """The object a request names is not in the tree."""


class ZuGross(Exception):
    pass


class KeinBild(Exception):
    pass


def jpeg_pruefen(daten):
    """Raises KeinBild unless the bytes are a JPEG picture that can be read (the content counts, not a header)."""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, GLib
    lader = GdkPixbuf.PixbufLoader()
    try:
        lader.write(daten)
        lader.close()
    except GLib.Error:
        try:
            lader.close()
        except GLib.Error:
            pass
        raise KeinBild()
    art = lader.get_format()
    if art is None or art.get_name() != "jpeg" or lader.get_pixbuf() is None:
        raise KeinBild()


def _holen(db, klasse, handle):
    """Objekt oder None (Gramps 6 wirft bei unbekanntem Handle HandleError statt None zu liefern)."""
    k = klasse.lower()
    if not handle or not getattr(db, f"has_{k}_handle")(handle):
        return None
    return getattr(db, f"get_{k}_from_handle")(handle)


def _ohne_change(d):
    return {k: v for k, v in d.items() if k != "change"} if isinstance(d, dict) else d


def _api(obj):
    from webapi import roh  # spät, webapi importiert dieses Modul
    return roh(obj)


def _sicher_schreiben(pfad, text):
    """Atomar: in Hilfsdatei schreiben, auf die Platte zwingen, dann umbenennen (POSIX rename, Windows os.replace)."""
    tmp = pfad + ".neu"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, pfad)
    if hasattr(os, "O_DIRECTORY"):  # Linux/macOS: auch den Verzeichniseintrag sichern
        fd = os.open(os.path.dirname(pfad), os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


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
            alt = _holen(db, "Event", r.ref)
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


def _jetzt(sekunden=False):
    return time.strftime("%Y-%m-%d %H:%M:%S" if sekunden else "%Y-%m-%d %H:%M")


class Vorschlaege:
    def __init__(self, dbid, ordner=None, alt_datei=None):
        """
        dbid: Kennung des Stammbaums; Vorschläge gehören zu genau diesem Baum.
        ordner: Ablage (Vorgabe: <Gramps-Datenordner>/mobileaccess/<dbid>).
        alt_datei: Ablage der Fassung 0.1.0 im Plugin-Ordner; wird einmal übernommen und umbenannt, nicht gelöscht.
        """
        self.dbid = dbid
        self.ordner = ordner or os.path.join(USER_DATA, "mobileaccess", dbid)
        os.makedirs(self.ordner, exist_ok=True)
        self.datei = os.path.join(self.ordner, "vorschlaege.json")
        self.protokoll = os.path.join(self.ordner, "protokoll.jsonl")
        # Handle -> {"daten": Objekt aus POST, "zeit": Eingang}: neue Ereignisse und Orte warten auf den Schreibwunsch,
        # der sie einhängt (nur im Speicher, Verfall nach OFFEN_FRIST)
        self.offen_objekte = {}
        self.jetzt = time.time
        self.alle = []
        if os.path.exists(self.datei):
            with open(self.datei, encoding="utf-8") as f:
                self.alle = json.load(f)
        self.beobachter = []
        # Handle -> True, wenn in Gramps gerade ein Bearbeitungsfenster für diesen Datensatz offen ist (setzt das
        # Gramplet). Gramps-Editoren prüfen beim Speichern nicht auf fremde Änderungen und würden einen übernommenen
        # Vorschlag mit ihrer Kopie überschreiben; daher wird dann weder übernommen noch zurückgeholt.
        self.editor_offen = None
        if alt_datei and os.path.exists(alt_datei):
            self._alte_uebernehmen(alt_datei)

    # ── Ablage ────────────────────────────────────────────────────────────
    @property
    def liste(self):
        return [v for v in self.alle if v["status"] == "offen"]

    @property
    def verlauf(self):
        return [v for v in self.alle if v["status"] != "offen"]

    def _speichern(self):
        _sicher_schreiben(self.datei, json.dumps(self.alle, ensure_ascii=False, indent=1))
        for b in self.beobachter:
            b()

    def _protokollieren(self, eintrag):
        """Nur anhängen, nie umschreiben; jede Zeile ein JSON-Objekt."""
        with open(self.protokoll, "a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def protokoll_eintraege(self, vid):
        if not os.path.exists(self.protokoll):
            return []
        with open(self.protokoll, encoding="utf-8") as f:
            return [e for e in (json.loads(z) for z in f if z.strip()) if e.get("vorschlag") == vid]

    def _alte_uebernehmen(self, alt_datei):
        """Vorschläge der Fassung 0.1.0 (Liste mit art 'ereignis_an_person') in die neue Form bringen."""
        with open(alt_datei, encoding="utf-8") as f:
            alte = json.load(f)
        for v in alte:
            if v.get("art") != "ereignis_an_person" or any(x["id"] == v["id"] for x in self.alle):
                continue
            ev = v["ereignis"]
            self.alle.append({
                "id": v["id"], "zeit": v["zeit"], "status": "offen", "titel": v.get("person_name", ""),
                "objekte": [
                    {"klasse": "Event", "handle": ev["handle"], "neu": True, "daten": ev},
                    {"klasse": "Person", "handle": v["person"], "neu": False, "name": v.get("person_name", ""),
                     "felder": {"event_ref_list": {"art": "anhaengen",
                                                   "eintraege": [{"ref": ev["handle"], "role": v["rolle"]}]}}},
                ],
            })
        self._speichern()
        os.replace(alt_datei, alt_datei + ".uebernommen")

    # ── von gwAnd ─────────────────────────────────────────────────────────
    def _verfall(self):
        grenze = self.jetzt() - OFFEN_FRIST
        self.offen_objekte = {h: e for h, e in self.offen_objekte.items() if e["zeit"] >= grenze}

    def _offen(self, handle):
        e = self.offen_objekte.get(handle)
        return e["daten"] if e else None

    def _vorschlag_mit_neuem(self, handle, status=("offen",)):
        """Vorschlag, der das Objekt mit diesem Handle neu anlegt, sonst None."""
        return next((v for v in self.alle if v["status"] in status
                     and any(o["neu"] and o["handle"] == handle for o in v["objekte"])), None)

    @staticmethod
    def _neu_objekt(klasse, daten):
        """Gramps-Objekt aus der Form, die gwAnd schickt; fehlende Felder bekommen die Vorgabe von Gramps."""
        try:
            obj = data_to_object(zurueck(daten, schema_von(klasse)))
        except Exception:
            obj = None
        if obj is None or obj.__class__.__name__ != klasse:
            raise Abgelehnt(_("The new record cannot be read"))
        return obj

    def objekte_anlegen(self, db, objekte):
        """
        POST /api/objects/ von gwAnd. Ereignisse und Orte allein warten auf den Schreibwunsch, der sie einhängt.
        Eine neue Person oder Familie wird sofort ein Vorschlag: gwAnd schickt für eine Person ohne Verwandtschaft
        nichts weiter, und ob noch eine Änderung an einer Familie folgt, ist hier nicht zu erkennen (dann wird
        derselbe Vorschlag erweitert, siehe aendern).
        """
        self._verfall()
        if not isinstance(objekte, list) or not all(isinstance(o, dict) and o.get("handle") for o in objekte):
            raise Abgelehnt(_("The new record cannot be read"))
        for o in objekte:
            klasse = o.get("_class")
            if klasse not in NEU_ERLAUBT:
                raise Abgelehnt(_("With Gramps Desktop, gwAnd cannot propose this yet ({kind})").format(kind=klasse))
            if (_holen(db, klasse, o["handle"]) is not None or o["handle"] in self.offen_objekte
                    or self._vorschlag_mit_neuem(o["handle"])):
                raise Konflikt(_("The record already exists in the tree (already accepted?)"))
            self._neu_objekt(klasse, o)
        if any(o["_class"] in ("Person", "Family") for o in objekte):
            self._vorschlag_aus_neuen(db, objekte)
        else:
            for o in objekte:
                self.offen_objekte[o["handle"]] = {"daten": o, "zeit": self.jetzt()}
        return [{"type": "add", "handle": o["handle"], "_class": o["_class"], "new": {"gramps_id": ""}}
                for o in objekte]

    def _mit_orten(self, eintraege):
        """Neue Orte, die auf ihren Verwender warten, kommen in denselben Vorschlag wie das Ereignis, das sie nennt."""
        da = {e["handle"] for e in eintraege}
        for e in list(eintraege):
            ort = e["daten"].get("place") if e["neu"] and e["klasse"] == "Event" else (
                e["felder"].get("place", {}).get("neu") if not e["neu"] and e["klasse"] == "Event" else None)
            if ort and ort not in da and self._offen(ort):
                eintraege.insert(0, {"klasse": "Place", "handle": ort, "neu": True, "daten": self._offen(ort),
                                     "text": [_("New place: {name}").format(name=self._ortsname(self._offen(ort)))]})
                da.add(ort)
        return eintraege

    def _vorschlag_aus_neuen(self, db, objekte):
        eintraege = self._mit_orten([{"klasse": o["_class"], "handle": o["handle"], "neu": True, "daten": o}
                                    for o in objekte])
        v = {"id": uuid.uuid4().hex, "zeit": _jetzt(), "status": "offen", "titel": "", "objekte": eintraege}
        grund = self._neue_pruefen(db, v)
        if grund:
            raise Abgelehnt(grund)
        for e in eintraege:
            if e["klasse"] == "Person":
                e["name"] = self._name(db, v, e["handle"])
                e["text"] = [self._person_zeile(v, e)]
            elif e["klasse"] == "Family":
                e["name"] = self._familie_titel(db, v, e["daten"])
                kinder = [self._name(db, v, c["ref"]) for c in e["daten"].get("child_ref_list") or []]
                e["text"] = [_("New family: {family}").format(family=e["name"]) + (
                    ", " + _("children: {names}").format(names="; ".join(kinder)) if kinder else "")]
            elif e["klasse"] == "Place" and "text" not in e:
                e["text"] = [_("New place: {name}").format(name=self._ortsname(e["daten"]))]
        v["titel"] = next((e["name"] for e in eintraege if e["klasse"] == "Person"),
                          next((e["name"] for e in eintraege if e["klasse"] == "Family"), ""))
        self.alle.append(v)
        self._speichern()  # erst danach antwortet das Gramplet gwAnd
        for e in eintraege:
            self.offen_objekte.pop(e["handle"], None)

    # ── Photos ────────────────────────────────────────────────────────────
    @staticmethod
    def _foto(v):
        """The entry of the new picture in a proposal, or None."""
        return next((o for o in v["objekte"] if o["neu"] and o["klasse"] == "Media" and o.get("datei")), None)

    def foto_pfad(self, v):
        """Where the picture of a proposal waits, or None if the proposal has none."""
        o = self._foto(v)
        return os.path.join(self.ordner, "fotos", o["datei"]) if o else None

    def foto_vorschlagen(self, db, person_handle, daten, text="", haupt=False):
        """
        A picture from gwAnd for a person, as a proposal: the file waits in the folder of Mobile Access. "Accept"
        copies it into the media folder of the tree, adds the media object and links it to the person.
        -> id of the proposal
        """
        person = _holen(db, "Person", person_handle)
        if person is None:
            raise Unbekannt()
        if len(daten) > FOTO_MAX:
            raise ZuGross()
        if len(text) > FOTO_TEXT_MAX:
            raise Abgelehnt(_("The description of the photo is too long (at most {count} characters)").format(
                count=FOTO_TEXT_MAX))
        if sum(1 for v in self.liste if self._foto(v)) >= FOTOS_HOECHSTENS:
            raise Konflikt(_("{count} photos are already waiting in Gramps Desktop. Accept or discard some there "
                             "first.").format(count=FOTOS_HOECHSTENS))
        jpeg_pruefen(daten)
        if not vollstaendig_umkehrbar(person, _api(person)):
            raise Abgelehnt(_("This record cannot be changed from gwAnd safely"))
        vid = uuid.uuid4().hex
        ordner = os.path.join(self.ordner, "fotos")
        os.makedirs(ordner, exist_ok=True)
        with open(os.path.join(ordner, vid + ".jpg"), "wb") as f:
            f.write(daten)
            f.flush()
            os.fsync(f.fileno())
        medium = Media()
        medium.set_handle(create_id())
        medium.set_mime_type("image/jpeg")
        medium.set_description(text)
        verweis = MediaRef()
        verweis.set_reference_handle(medium.handle)
        zeile = _("New main picture") if haupt else _("New photo")
        name = namen.display(person)
        self.alle.append({"id": vid, "zeit": _jetzt(), "status": "offen", "titel": name, "objekte": [
            {"klasse": "Media", "handle": medium.handle, "neu": True, "daten": _api(medium), "datei": vid + ".jpg",
             "text": [f"{zeile}: {text}" if text else zeile]},
            {"klasse": "Person", "handle": person_handle, "neu": False, "name": name,
             "felder": {"media_list": {"art": "voranstellen" if haupt else "anhaengen",
                                       "eintraege": [object_to_dict(verweis)], "text": []}}}]})
        self._speichern()  # only then gwAnd gets its answer
        return vid

    def _foto_ablegen(self, db, v, o):
        """Copies the waiting picture into the media folder of the tree and enters path and checksum. -> full path"""
        from gramps.gen.utils.file import create_checksum, media_path
        person = next((_holen(db, "Person", x["handle"]) for x in v["objekte"] if x["klasse"] == "Person"), None)
        ordner = os.path.join(media_path(db), FOTO_ORDNER)
        stamm = time.strftime("%Y-%m-%d_%H%M%S") + ("_" + "".join(
            c for c in person.gramps_id if c.isalnum() or c in "-_") if person is not None else "")
        try:
            os.makedirs(ordner, exist_ok=True)
            name, i = stamm + ".jpg", 1
            while os.path.exists(os.path.join(ordner, name)):
                i += 1
                name = f"{stamm}_{i}.jpg"
            ziel = os.path.join(ordner, name)
            shutil.copyfile(self.foto_pfad(v), ziel)
        except OSError:
            raise Abgelehnt(_("The picture could not be saved in the media folder of the tree ({folder})").format(
                folder=ordner))
        o["daten"]["path"] = os.path.join(FOTO_ORDNER, name)
        o["daten"]["checksum"] = create_checksum(ziel)
        if not o["daten"].get("desc"):
            o["daten"]["desc"] = os.path.splitext(name)[0]  # like Gramps, which takes the file name when there is no title
        return ziel

    def _fotos_aufraeumen(self):
        """Of the discarded proposals only the newest keep their picture; accepted ones never need theirs again."""
        verworfen = [v for v in self.alle if v["status"] == "verworfen" and self._foto(v)]
        weg = verworfen[:-FOTOS_HOECHSTENS] if len(verworfen) > FOTOS_HOECHSTENS else []
        weg += [v for v in self.alle if v["status"] in ("uebernommen", "zurueckgeholt") and self._foto(v)]
        for v in weg:
            try:
                os.remove(self.foto_pfad(v))
            except OSError:
                pass

    # ── Namen und Zeilen für neue Personen und Familien ───────────────────
    @staticmethod
    def _ortsname(daten):
        return ((daten.get("name") or {}).get("value") or daten.get("title") or "").strip()

    def _name(self, db, v, handle):
        """Anzeigename einer Person: aus dem Baum oder, wenn der Vorschlag sie neu anlegt, aus dem Vorschlag."""
        neu = next((o for o in v["objekte"] if o["neu"] and o["klasse"] == "Person" and o["handle"] == handle), None)
        if neu:
            return namen.display(self._neu_objekt("Person", neu["daten"]))
        person = _holen(db, "Person", handle)
        return namen.display(person) if person else "?"

    def _person_zeile(self, v, e):
        neu = {o["handle"]: o for o in v["objekte"] if o["neu"] and o["klasse"] == "Event"}
        ereignisse = [self.ereignis_text(neu[r["ref"]]["daten"]) for r in e["daten"].get("event_ref_list") or []
                      if r.get("ref") in neu]
        return _("New person: {name}").format(name=e["name"]) + (f" ({'; '.join(ereignisse)})" if ereignisse else "")

    def _familie_titel(self, db, v, daten):
        """„Vater ⚭ Mutter“ aus den Angaben einer Familie in API-Form; nur ein Elternteil: nur dessen Name."""
        eltern = [self._name(db, v, daten.get(k)) for k, _vater in ELTERN if daten.get(k)]
        return " ⚭ ".join(eltern) if eltern else (daten.get("gramps_id") or _("family without parents"))

    def _neue_pruefen(self, db, v):
        """Grund, warum die neuen Objekte des Vorschlags nicht angelegt werden können, sonst None."""
        neu = {o["handle"]: o["klasse"] for o in v["objekte"] if o["neu"]}

        def gibt(klasse, handle):
            return neu.get(handle) == klasse or _holen(db, klasse, handle) is not None
        for o in v["objekte"]:
            if not o["neu"]:
                continue
            d = o["daten"]
            if _holen(db, o["klasse"], o["handle"]) is not None:
                return _("The record already exists in the tree (already accepted?)")
            if o["klasse"] == "Event" and d.get("place") and not gibt("Place", d["place"]):
                return _("The place of the proposal is missing in the tree")
            if o["klasse"] == "Person":
                if d.get("family_list") or d.get("parent_family_list"):
                    return _("The new record cannot be read")
                if any(not gibt("Event", r.get("ref")) for r in d.get("event_ref_list") or []):
                    return _("The event to be linked is missing")
            if o["klasse"] == "Family":
                leute = [d.get(k) for k, _vater in ELTERN if d.get(k)] + [c.get("ref") for c in d.get("child_ref_list") or []]
                if len(set(leute)) != len(leute):
                    return _("A person appears twice in the family")
                if any(not gibt("Person", h) for h in leute):
                    return _("A person of the family is missing in the tree (still waiting as a proposal?)")
                if any(not gibt("Event", r.get("ref")) for r in d.get("event_ref_list") or []):
                    return _("The event to be linked is missing")
        return None

    def loeschen(self, handle):
        """
        DELETE von gwAnd. gwAnd nimmt so neue Objekte zurück, wenn der zweite Schritt eines Vorgangs scheitert. Nur
        das geht: ein noch wartendes neues Objekt oder ein Vorschlag, der es neu anlegt und noch nicht übernommen ist.
        Am Baum selbst löscht gwAnd über Gramps Desktop nichts.
        """
        if self.offen_objekte.pop(handle, None) is not None:
            return
        v = self._vorschlag_mit_neuem(handle, ("offen", "zurueckgenommen"))
        if v is None:
            raise Abgelehnt(_("With Gramps Desktop, gwAnd cannot delete anything"))
        if v["status"] == "offen":
            v["status"], v["erledigt"] = "zurueckgenommen", _jetzt()
            self._protokollieren({"zeit": _jetzt(True), "vorschlag": v["id"], "aktion": "zurueckgenommen"})
            self._speichern()

    def aendern(self, db, art, handle, neu):
        """PUT /api/<art>/<handle> von gwAnd: Unterschied zum heutigen Stand als Vorschlag speichern."""
        self._verfall()
        klasse = ART_ZU_KLASSE.get(art) if art in AENDERBAR else None
        obj = _holen(db, klasse, handle) if klasse else None
        if obj is None:
            raise Abgelehnt(_("Object not found"))
        if not isinstance(neu, dict):
            raise Abgelehnt(_("The new record cannot be read"))
        if neu.get("change") is not None and neu["change"] != obj.change:
            raise Konflikt(_("This record was changed in Gramps in the meantime. Please reload and try again."))
        heute = _api(obj)
        if not vollstaendig_umkehrbar(obj, heute):
            raise Abgelehnt(_("This record cannot be changed from gwAnd safely"))
        schema = schema_von(klasse)["properties"]
        felder = {}
        def gleichwertig(k, a, b):
            # in Gramps-Form vergleichen: gwAnd schickt etwa ein Datum ohne "year" und mit sortval 0 oder eine Art
            # als {value, string} statt als Text; das ist keine Änderung
            try:
                return gleich(zurueck(a, schema[k]), zurueck(b, schema[k]))
            except Exception:
                return gleich(a, b)
        for k, wert in neu.items():
            if k in NUR_LESEN or k not in schema or gleichwertig(k, wert, heute.get(k)):
                continue
            alt = heute.get(k)
            if isinstance(alt, list) and isinstance(wert, list) and len(wert) > len(alt) and gleich(wert[:len(alt)], alt):
                felder[k] = {"art": "anhaengen", "eintraege": wert[len(alt):]}
            else:
                felder[k] = {"art": "setzen", "alt": alt, "neu": wert}
        self._abgeleitete_weglassen(felder)
        for k, f in felder.items():
            if f["art"] not in ERLAUBT.get(klasse, {}).get(k, set()):
                raise Abgelehnt(_("This change is not possible with Gramps Desktop yet ({field})").format(
                    field=self.feldname(k)))
        if not felder:
            return
        if klasse == "Event":
            grund = self._ereignis_nur_eine_person(db, handle)
            if grund:
                raise Abgelehnt(grund)
            ort = felder.get("place", {}).get("neu")
            if ort and _holen(db, "Place", ort) is None and not self._offen(ort):
                raise Abgelehnt(_("The place of the proposal is missing in the tree"))
        if klasse == "Family":
            grund = self._familie_pruefen(db, heute, felder)
            if grund:
                raise Abgelehnt(grund)
        ueberschneidung = self._ueberschneidung(handle, felder)
        if ueberschneidung:
            raise Konflikt(_("A proposal for this record is still waiting in Gramps ({field}). Accept or discard it "
                             "first.").format(field=self.feldname(ueberschneidung)))
        for k, f in felder.items():
            if f["art"] == "setzen":
                f["alt_text"] = self.feld_text(db, k, f["alt"])
                f["neu_text"] = self.feld_text(db, k, f["neu"])
        objekte = []
        for k, f in felder.items():
            if f["art"] == "anhaengen" and k == "event_ref_list":
                for r in f["eintraege"]:
                    if self._offen(r.get("ref")):
                        objekte.append({"klasse": "Event", "handle": r["ref"], "neu": True,
                                        "daten": self._offen(r["ref"])})
                    elif _holen(db, "Event", r.get("ref")) is None:
                        raise Abgelehnt(_("The event to be linked is missing"))
        # Verweist die Familie auf eine Person, die noch als Vorschlag wartet, gehört die Änderung zu diesem Vorschlag
        ziel = self._ziel_vorschlag(felder) if klasse == "Family" else None
        v = {"id": uuid.uuid4().hex, "zeit": _jetzt(), "status": "offen", "titel": "", "objekte": []}
        sicht = dict(ziel or v, objekte=list((ziel or v)["objekte"]))  # zum Prüfen und Benennen, noch nichts gespeichert
        name = (namen.display(obj) if klasse == "Person" else self._familie_titel(db, sicht, heute)
                if klasse == "Family" else self._ereignis_titel(db, obj))
        eintrag = {"klasse": klasse, "handle": handle, "neu": False, "name": name, "felder": felder}
        if klasse == "Event":  # ein offenes Personenfenster speichert auch dessen Ereignisse
            eintrag["person"] = self._bezuege(db, handle)[0][1]
        objekte.append(eintrag)
        objekte = self._mit_orten(objekte)
        sicht["objekte"] += objekte
        grund = self._neue_pruefen(db, sicht)
        if grund:
            raise Abgelehnt(grund)
        if klasse == "Family":
            self._familie_texte(db, sicht, heute, eintrag)
        if ziel:
            ziel["objekte"] += objekte
        else:
            v["titel"], v["objekte"] = name, objekte
            self.alle.append(v)
        self._speichern()  # erst danach antwortet das Gramplet gwAnd
        for o in objekte:
            self.offen_objekte.pop(o["handle"], None)

    # ── Familien ──────────────────────────────────────────────────────────
    def _familie_pruefen(self, db, heute, felder):
        """Grund, warum diese Änderung an einer Familie nicht vorgeschlagen werden kann, sonst None."""
        def person_da(h):
            return _holen(db, "Person", h) is not None or self._vorschlag_mit_neuem(h) is not None
        mitglieder = ({heute.get(k) for k, _vater in ELTERN if heute.get(k)}
                      | {c.get("ref") for c in heute.get("child_ref_list") or []})
        fehlt = _("A person of the family is missing in the tree (still waiting as a proposal?)")
        doppelt = _("A person appears twice in the family")
        for k, _vater in ELTERN:
            f = felder.get(k)
            if not f:
                continue
            if bool(f["alt"]) == bool(f["neu"]):
                return _("Replacing a parent in one step is not possible with Gramps Desktop yet; remove first")
            if f["neu"] and not person_da(f["neu"]):
                return fehlt
            if f["neu"] in mitglieder:
                return doppelt
        f = felder.get("child_ref_list")
        if f and f["art"] == "anhaengen":
            refs = [r.get("ref") for r in f["eintraege"]]
            if any(not r or not person_da(r) for r in refs):
                return fehlt
            if len(set(refs)) != len(refs) or mitglieder & set(refs):
                return doppelt
        if f and f["art"] == "setzen":  # nur lösen oder umordnen: jeder Eintrag muss unverändert schon da sein
            rest = list(f["alt"])
            for n in f["neu"]:
                treffer = next((a for a in rest if gleich(a, n)), None)
                if treffer is None:
                    return _("Children can only be added, removed or reordered")
                rest.remove(treffer)
        return None

    @staticmethod
    def _familie_personen(felder):
        """Personen, die die Änderung in die Familie bringt: neuer Elternteil, angehängte Kinder."""
        f = felder.get("child_ref_list")
        return ([felder[k]["neu"] for k, _vater in ELTERN if k in felder and felder[k]["neu"]]
                + ([r.get("ref") for r in f["eintraege"]] if f and f["art"] == "anhaengen" else []))

    def _ziel_vorschlag(self, felder):
        ziele = {}
        for h in self._familie_personen(felder):
            v = self._vorschlag_mit_neuem(h)
            if v:
                ziele[v["id"]] = v
        if len(ziele) > 1:
            raise Abgelehnt(_("The people involved wait in different proposals. Accept those in Gramps first."))
        return next(iter(ziele.values()), None)

    def _familie_texte(self, db, v, heute, eintrag):
        """Lesbare Zeilen je Feld, beim Anlegen festgehalten (die Namen stehen später vielleicht anders im Baum)."""
        familie, felder = eintrag["name"], eintrag["felder"]
        texte = {("father_handle", True): _("New father in family {family}: {name}"),
                 ("father_handle", False): _("Father removed from family {family}: {name}"),
                 ("mother_handle", True): _("New mother in family {family}: {name}"),
                 ("mother_handle", False): _("Mother removed from family {family}: {name}")}
        for k, _vater in ELTERN:
            f = felder.get(k)
            if f:
                f["text"] = [texte[k, bool(f["neu"])].format(family=familie, name=self._name(db, v, f["neu"] or f["alt"]))]
        f = felder.get("child_ref_list")
        if f and f["art"] == "anhaengen":
            f["text"] = [_("New child in family {family}: {name}").format(family=familie, name=self._name(db, v, r["ref"]))
                         for r in f["eintraege"]]
        elif f:
            alt, neu = [c.get("ref") for c in f["alt"]], [c.get("ref") for c in f["neu"]]
            f["text"] = [_("Child removed from family {family}: {name}").format(family=familie, name=self._name(db, v, h))
                         for h in alt if h not in neu]
            if [h for h in alt if h in neu] != neu:
                f["text"].append(_("Children of family {family} reordered: {names}").format(
                    family=familie, names="; ".join(self._name(db, v, h) for h in neu)))

    def _mitgeaendert(self, db, v):
        """
        Personen im Baum, deren Verweise auf Familien sich mit dem Vorschlag ändern (family_list der Eltern,
        parent_family_list der Kinder), ohne dass sie selbst im Vorschlag stehen. Sie werden in derselben Transaktion
        geschrieben, stehen im Protokoll und sperren bei offenem Bearbeitungsfenster.
        """
        neu = {o["handle"] for o in v["objekte"] if o["neu"]}
        aus = []

        def dazu(h):
            if h and h not in neu and h not in aus and _holen(db, "Person", h) is not None:
                aus.append(h)
        for o in v["objekte"]:
            if o["klasse"] != "Family":
                continue
            if o["neu"]:
                for h in [o["daten"].get(k) for k, _vater in ELTERN] + [c.get("ref") for c in o["daten"].get("child_ref_list") or []]:
                    dazu(h)
                continue
            f = o["felder"]
            for k, _vater in ELTERN:
                if k in f:
                    dazu(f[k]["alt"])
                    dazu(f[k]["neu"])
            c = f.get("child_ref_list")
            if c and c["art"] == "anhaengen":
                for r in c["eintraege"]:
                    dazu(r.get("ref"))
            elif c:
                bleiben = {x.get("ref") for x in c["neu"]}
                for x in c["alt"]:
                    if x.get("ref") not in bleiben:
                        dazu(x.get("ref"))
        return aus

    @staticmethod
    def _verweise_pflegen(db, alt, neu, trans):
        """
        Wie Gramps (und Gramps Web) es halten: Eltern führen die Familie in family_list, Kinder in parent_family_list.
        alt = Familie vor der Änderung oder None bei einer neuen Familie.
        """
        h = neu.get_handle()

        def aendern(person_handle, tun):
            person = _holen(db, "Person", person_handle)
            if person is not None:
                tun(person)
                db.commit_person(person, trans)
        for hole in ("get_father_handle", "get_mother_handle"):
            a, n = (getattr(alt, hole)() if alt else None), getattr(neu, hole)()
            if a == n:
                continue
            if a:
                aendern(a, lambda p: p.remove_family_handle(h))
            if n:
                aendern(n, lambda p: p.add_family_handle(h))
        alt_kinder = [c.ref for c in alt.get_child_ref_list()] if alt else []
        neu_kinder = [c.ref for c in neu.get_child_ref_list()]
        for k in alt_kinder:
            if k not in neu_kinder:
                aendern(k, lambda p: p.remove_parent_family_handle(h))
        for k in neu_kinder:
            if k not in alt_kinder:
                aendern(k, lambda p: p.add_parent_family_handle(h))

    def wartende(self, db):
        """Wartende Vorschläge für gwAnd („ausstehend“): was sie ändern und welche Personen und Familien sie betreffen."""
        aus = []
        for v in self.liste:
            alte = [o for o in v["objekte"] if not o["neu"]]
            personen = ([o["handle"] for o in alte if o["klasse"] == "Person"]
                        + [o["person"] for o in alte if o.get("person")] + self._mitgeaendert(db, v))
            aus.append({"id": v["id"], "time": v["zeit"], "title": v["titel"], "lines": self.zeilen(v),
                        "people": list(dict.fromkeys(personen)),
                        "families": [o["handle"] for o in alte if o["klasse"] == "Family"],
                        "new_people": [dict({"handle": o["handle"], "name": o.get("name", "")},
                                            **self._platz(v, o["handle"]))
                                       for o in v["objekte"] if o["neu"] and o["klasse"] == "Person"]})
        return aus

    @staticmethod
    def _platz(v, handle):
        """Wohin eine neue Person mit dem Vorschlag kommt: Familie und Rolle (father, mother, child), sonst leer."""
        for o in v["objekte"]:
            if o["klasse"] != "Family":
                continue
            if o["neu"]:
                d = o["daten"]
                eltern = {d.get("father_handle"): "father", d.get("mother_handle"): "mother"}
                kinder = [c.get("ref") for c in d.get("child_ref_list") or []]
            else:
                f = o["felder"]
                eltern = {f[k]["neu"]: k.split("_")[0] for k, _vater in ELTERN if k in f}
                c = f.get("child_ref_list")
                kinder = [r.get("ref") for r in c["eintraege"]] if c and c["art"] == "anhaengen" else []
            rolle = eltern.get(handle) or ("child" if handle in kinder else None)
            if rolle:
                return {"family": o["handle"], "family_new": o["neu"], "role": rolle}
        return {}

    @staticmethod
    def _abgeleitete_weglassen(felder):
        """
        gwAnd setzt beim Anhängen der ersten Geburt bzw. des ersten Todes birth_ref_index/death_ref_index auf den neuen
        Verweis. Das ergibt sich beim Übernehmen ohnehin (einsortieren), auf dem dann gültigen Platz; der Index aus
        gwAnd wäre nach dem Einsortieren falsch. Nur dieser Fall wird weggelassen: alter Wert -1, neuer Wert zeigt auf
        einen angehängten Verweis.
        """
        dazu = felder.get("event_ref_list")
        if not dazu or dazu["art"] != "anhaengen":
            return
        for k in ("birth_ref_index", "death_ref_index"):
            f = felder.get(k)
            if f and f["art"] == "setzen" and f["alt"] == -1 and isinstance(f["neu"], int) and f["neu"] >= 0:
                del felder[k]

    def _ueberschneidung(self, handle, felder):
        """
        Feld, das schon ein wartender Vorschlag für denselben Datensatz ändert, sonst None. Zwei Vorschläge, die nur
        anhängen, vertragen sich; sonst würde der zweite beim Übernehmen ohnehin als Konflikt stehen bleiben.
        """
        for v in self.liste:
            for o in v["objekte"]:
                if o["handle"] != handle or o["neu"]:
                    continue
                for k, f in felder.items():
                    g = o["felder"].get(k)
                    if g and not (g["art"] == f["art"] == "anhaengen"):
                        return k
        return None

    @staticmethod
    def _bezuege(db, handle):
        return list(db.find_backlink_handles(handle))

    def _ereignis_nur_eine_person(self, db, handle):
        """Ein Ereignis darf nur geändert werden, wenn genau eine Person darauf verweist (kein Familienereignis)."""
        bezuege = self._bezuege(db, handle)
        if len(bezuege) != 1 or bezuege[0][0] != "Person":
            return _("This event concerns more than one person or a family; that is not possible with Gramps Desktop "
                     "yet")
        return None

    def _ereignis_titel(self, db, ev):
        bezuege = self._bezuege(db, ev.handle)
        person = _holen(db, "Person", bezuege[0][1]) if bezuege and bezuege[0][0] == "Person" else None
        return f"{namen.display(person)}: {ev.get_type()}" if person else f"{ev.get_type()} {ev.gramps_id}"

    @staticmethod
    def feldname(k):
        return {"primary_name": _("Name"), "gender": _("Gender"), "type": _("Type"), "date": _("Date"),
                "place": _("Place"), "description": _("Description"), "event_ref_list": _("Events"),
                "birth_ref_index": _("Birth"), "death_ref_index": _("Death"), "father_handle": _("Father"),
                "mother_handle": _("Mother"), "child_ref_list": _("Children")}.get(k, k)

    @staticmethod
    def feld_text(db, k, wert):
        """Wert eines Feldes so, wie Gramps ihn anzeigt (beim Anlegen des Vorschlags festgehalten)."""
        try:
            if k == "primary_name":
                return namen.display_name(data_to_object(zurueck(wert, schema_von("Person")["properties"][k])))
            if k == "gender":
                return {0: _("female"), 1: _("male"), 2: _("unknown")}.get(wert, str(wert))
            if k == "type":
                return str(data_to_object(zurueck(wert, schema_von("Event")["properties"][k])))
            if k == "date":
                d = data_to_object(zurueck(wert, schema_von("Event")["properties"][k]))
                return datumsanzeige.display(d) if not d.is_empty() else _("without date")
            if k == "description":
                return wert if wert else _("empty")
            if k == "place":
                if not wert:
                    return _("no place")
                from gramps.gen.display.place import displayer as orte
                ort = _holen(db, "Place", wert)
                return orte.display(db, ort) if ort else wert
            if k == "event_ref_list":
                teile = []
                for r in wert:
                    ev = _holen(db, "Event", r.get("ref"))
                    text = str(ev.get_type()) if ev else "?"
                    alter = [a.get("value") for a in r.get("attribute_list", [])
                             if a.get("type") in ("Age", {"_class": "AttributeType", "value": 10, "string": ""})]
                    teile.append(text + (f" ({_('Age')} {alter[0]})" if alter else ""))
                return ", ".join(teile)
        except Exception:  # Anzeige darf nie das Speichern verhindern
            pass
        return json.dumps(wert, ensure_ascii=False)[:120]

    # ── Anzeige ───────────────────────────────────────────────────────────
    @staticmethod
    def _ereignis(daten):
        return data_to_object(zurueck(daten, schema_von("Event")))

    @classmethod
    def ereignis_text(cls, daten):
        ev = cls._ereignis(daten)
        d = ev.get_date_object()
        datum = datumsanzeige.display(d) if d and not d.is_empty() else _("without date")
        text = f' "{ev.get_description()}"' if ev.get_description() else ""
        return f"{ev.get_type()} {datum}{text}"

    @classmethod
    def zeilen(cls, v):
        """Was der Vorschlag ändert, Zeile für Zeile, wie Gramps es anzeigt."""
        neu = {o["handle"]: o for o in v["objekte"] if o["neu"]}
        aus = []
        for o in v["objekte"]:
            if o["neu"]:
                aus.extend(o.get("text", []))
                continue
            for k, f in o["felder"].items():
                if "text" in f:
                    aus.extend(f["text"])
                elif f["art"] == "anhaengen" and k == "event_ref_list":
                    for r in f["eintraege"]:
                        text = (_("New event: {event}").format(event=cls.ereignis_text(neu[r["ref"]]["daten"]))
                                if r["ref"] in neu else _("Link existing event"))
                        alter = cls._alter(r)
                        aus.append(text + (f" ({_('Age')} {alter})" if alter else ""))
                elif f["art"] == "anhaengen":
                    aus.append(_("{field}: {count} added").format(field=cls.feldname(k), count=len(f["eintraege"])))
                elif k not in UNSICHTBAR:
                    aus.append(_("{field}: {old} → {new}").format(
                        field=cls.feldname(k),
                        old=f.get("alt_text") or json.dumps(f["alt"], ensure_ascii=False)[:80],
                        new=f.get("neu_text") or json.dumps(f["neu"], ensure_ascii=False)[:80]))
        return aus

    @staticmethod
    def _alter(ref):
        """Alter am Ereignisverweis (Attribut Age, wie beim GEDCOM-Import von Gramps), sonst leer."""
        for a in ref.get("attribute_list") or []:
            t = a.get("type")
            if t == "Age" or (isinstance(t, dict) and t.get("value") == 10):
                return a.get("value", "")
        return ""

    @classmethod
    def beschreibung(cls, v):
        return f"{v['titel']}: " + "; ".join(cls.zeilen(v))

    # ── Prüfen und Übernehmen in Gramps Desktop ───────────────────────────
    def _editor_grund(self, objekte):
        if self.editor_offen:
            for o in objekte:
                if self.editor_offen(o["handle"]) or (o.get("person") and self.editor_offen(o["person"])):
                    return _("{name} is open in an edit window in Gramps. Close it first, otherwise saving it would "
                             "overwrite the change.").format(name=o.get("name") or o["handle"])
        return None

    def pruefen(self, db, v, mit_editor=True):
        """
        None, wenn der Vorschlag übernommen werden kann, sonst der Grund. mit_editor=False: nur die dauerhaften
        Gründe (Konflikt, fehlender Datensatz), nicht ein gerade offenes Bearbeitungsfenster.
        """
        neu = {o["handle"]: o["klasse"] for o in v["objekte"] if o["neu"]}
        if self._foto(v) and not os.path.exists(self.foto_pfad(v)):
            return _("The picture of this proposal is no longer there")
        if mit_editor:
            grund = self._editor_grund(v["objekte"] + [{"handle": h, "name": self._name(db, v, h)}
                                                       for h in self._mitgeaendert(db, v)])
            if grund:
                return grund
        grund = self._neue_pruefen(db, v)
        if grund:
            return grund
        for o in v["objekte"]:
            if o["neu"]:
                continue
            obj = _holen(db, o["klasse"], o["handle"])
            if obj is None:
                return _("{name} no longer exists in the tree").format(name=o.get("name", ""))
            heute = _api(obj)
            if not vollstaendig_umkehrbar(obj, heute):
                return _("This record cannot be changed from gwAnd safely")
            if o["klasse"] == "Event":
                grund = self._ereignis_nur_eine_person(db, o["handle"])
                if grund:
                    return grund
                ort = o["felder"].get("place", {}).get("neu")
                if ort and neu.get(ort) != "Place" and _holen(db, "Place", ort) is None:
                    return _("The place of the proposal is missing in the tree")
            for k, f in o["felder"].items():
                if f["art"] == "setzen" and not gleich(heute.get(k), f["alt"]):
                    return _("Changed in Gramps in the meantime ({field}); not accepted to avoid overwriting it").format(
                        field=self.feldname(k))
                if f["art"] == "anhaengen" and k == "event_ref_list":
                    for r in f["eintraege"]:
                        if neu.get(r["ref"]) != "Event" and _holen(db, "Event", r["ref"]) is None:
                            return _("The event to be linked is missing")
            if o["klasse"] == "Family":
                mitglieder = ({heute.get(k) for k, _vater in ELTERN if heute.get(k)}
                              | {c.get("ref") for c in heute.get("child_ref_list") or []})
                for h in self._familie_personen(o["felder"]):
                    if neu.get(h) != "Person" and _holen(db, "Person", h) is None:
                        return _("A person of the family is missing in the tree (still waiting as a proposal?)")
                    if h in mitglieder:
                        return _("Changed in Gramps in the meantime ({field}); not accepted to avoid overwriting "
                                 "it").format(field=self.feldname("child_ref_list"))
        return None

    def uebernehmen(self, db, vid):
        v = next(x for x in self.alle if x["id"] == vid and x["status"] == "offen")
        grund = self.pruefen(db, v)
        if grund:
            raise Abgelehnt(grund)
        neue = sorted((o for o in v["objekte"] if o["neu"]), key=lambda o: REIHENFOLGE.index(o["klasse"]))
        alte = [o for o in v["objekte"] if not o["neu"]]
        # Reihenfolge wie beim Schreiben; Zurückholen geht sie rückwärts (erst Verweise, zuletzt die neuen Objekte)
        betroffen = [(o["klasse"], o["handle"]) for o in neue + alte]
        betroffen += [("Person", h) for h in self._mitgeaendert(db, v) if ("Person", h) not in betroffen]
        vorher = {}
        for klasse, h in betroffen:
            obj = _holen(db, klasse, h)
            vorher[h] = object_to_dict(obj) if obj is not None else None
        neue_obj = {}
        abgelegt = [self._foto_ablegen(db, v, o) for o in neue if o["klasse"] == "Media" and o.get("datei")]
        try:
            self._schreiben(db, v, neue, alte, neue_obj)
        except Exception:
            for pfad in abgelegt:  # nothing reached the tree, so the copy must not stay either
                try:
                    os.remove(pfad)
                except OSError:
                    pass
            raise
        self._protokollieren({"zeit": _jetzt(True), "vorschlag": vid, "aktion": "uebernommen",
                              "objekte": [{"klasse": klasse, "handle": h, "vorher": vorher[h],
                                           "nachher": object_to_dict(_holen(db, klasse, h))} for klasse, h in betroffen]})
        v["status"], v["erledigt"] = "uebernommen", _jetzt()
        self._speichern()
        self._fotos_aufraeumen()
        return [db_obj.gramps_id for db_obj in (_holen(db, o["klasse"], o["handle"]) for o in neue)]

    def _schreiben(self, db, v, neue, alte, neue_obj):
        with DbTxn(f"gwAnd: {self.beschreibung(v)}"[:200], db) as trans:
            for o in neue:
                obj = self._neu_objekt(o["klasse"], o["daten"])
                obj.set_handle(o["handle"])  # Handle von gwAnd, damit das Handy es wiedererkennt
                obj.set_gramps_id(None)      # die Nummer vergibt Gramps
                getattr(db, f"add_{o['klasse'].lower()}")(obj, trans)
                if o["klasse"] == "Family":
                    self._verweise_pflegen(db, None, obj, trans)
                neue_obj[o["handle"]] = obj
            for o in alte:
                alt_obj = _holen(db, o["klasse"], o["handle"])
                d = object_to_dict(alt_obj)
                schema = schema_von(o["klasse"])["properties"]
                for k, f in o["felder"].items():
                    if f["art"] == "setzen":
                        d[k] = zurueck(f["neu"], schema[k])
                    elif f["art"] == "anhaengen" and k != "event_ref_list":
                        d[k] = d[k] + [zurueck(x, schema[k]["items"]) for x in f["eintraege"]]
                    elif f["art"] == "voranstellen":  # the main picture of a person is the first of its list
                        d[k] = [zurueck(x, schema[k]["items"]) for x in f["eintraege"]] + d[k]
                obj = data_to_object(d)
                f = o["felder"].get("event_ref_list")
                if f and f["art"] == "anhaengen":
                    for r in f["eintraege"]:
                        ref = data_to_object(zurueck(r, schema["event_ref_list"]["items"]))
                        if o["klasse"] == "Person":
                            einsortieren(db, obj, ref, neue_obj.get(r["ref"]) or _holen(db, "Event", r["ref"]))
                        else:
                            obj.add_event_ref(ref)
                if o["klasse"] == "Family":
                    self._verweise_pflegen(db, alt_obj, obj, trans)
                getattr(db, f"commit_{o['klasse'].lower()}")(obj, trans)

    def verwerfen(self, vid):
        v = next(x for x in self.alle if x["id"] == vid and x["status"] == "offen")
        v["status"], v["erledigt"] = "verworfen", _jetzt()
        self._protokollieren({"zeit": _jetzt(True), "vorschlag": vid, "aktion": "verworfen"})
        self._speichern()
        self._fotos_aufraeumen()

    def wiederherstellen(self, vid):
        """Verworfenen Vorschlag wieder in die offene Liste holen."""
        v = next(x for x in self.alle if x["id"] == vid and x["status"] == "verworfen")
        if self._foto(v) and not os.path.exists(self.foto_pfad(v)):
            raise Abgelehnt(_("The picture of this proposal is no longer there"))
        v["status"] = "offen"
        v.pop("erledigt", None)
        self._protokollieren({"zeit": _jetzt(True), "vorschlag": vid, "aktion": "wiederhergestellt"})
        self._speichern()

    def zurueckholen(self, db, vid):
        """
        Übernommenen Vorschlag rückgängig machen, auch nach einem Neustart von Gramps: nur wenn jedes betroffene
        Objekt noch genau so ist wie direkt nach dem Übernehmen; sonst Konflikt, nichts wird geschrieben.
        """
        v = next(x for x in self.alle if x["id"] == vid and x["status"] == "uebernommen")
        eintrag = next((e for e in reversed(self.protokoll_eintraege(vid)) if e["aktion"] == "uebernommen"), None)
        if eintrag is None:
            raise Abgelehnt(_("No log entry for this proposal"))
        grund = self._editor_grund([dict(o, name=v["titel"] if o["klasse"] == "Person" else "") for o in eintrag["objekte"]])
        if grund:
            raise Abgelehnt(grund)
        for o in eintrag["objekte"]:
            obj = _holen(db, o["klasse"], o["handle"])
            if obj is None or not gleich(_ohne_change(object_to_dict(obj)), _ohne_change(o["nachher"])):
                raise Abgelehnt(_("Changed in Gramps since it was accepted; not reverted to avoid losing that change"))
        with DbTxn(f"gwAnd: {_('Revert')} {v['titel']}"[:200], db) as trans:
            for o in reversed(eintrag["objekte"]):
                if o["vorher"] is None:
                    getattr(db, f"remove_{o['klasse'].lower()}")(o["handle"], trans)
                else:
                    getattr(db, f"commit_{o['klasse'].lower()}")(data_to_object(o["vorher"]), trans)
        self._protokollieren({"zeit": _jetzt(True), "vorschlag": vid, "aktion": "zurueckgeholt",
                              "objekte": [{"klasse": o["klasse"], "handle": o["handle"]} for o in eintrag["objekte"]]})
        v["status"], v["erledigt"] = "zurueckgeholt", _jetzt()
        self._speichern()
