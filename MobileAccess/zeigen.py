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
"Look at this": a list the user of Gramps Desktop fills for the phone.

The Gramplet puts entries of the open tree on the list (a person, a family, a place ...); gwAnd fetches it with
GET /api/desktop/lookat/ and shows it (server feature "lookat", an extension of Mobile Access without a counterpart
in Gramps Web). The list changes nothing in the tree. It is kept for each tree in the data folder of Gramps and is
the same for every paired phone. "version" rises with every change, so a phone can see cheaply whether to reload.
"""
import json
import os
import time
import uuid

from gramps.gen.const import USER_DATA
from gramps.gen.display.name import displayer as namen
from gramps.gen.display.place import displayer as orte
from gramps.gen.utils.db import get_participant_from_event

# kind as the phone gets it -> (navigation type of Gramps, name in the methods of the database)
ARTEN = {"person": ("Person", "person"), "family": ("Family", "family"), "event": ("Event", "event"),
         "place": ("Place", "place"), "source": ("Source", "source"), "citation": ("Citation", "citation"),
         "repository": ("Repository", "repository"), "note": ("Note", "note"), "media": ("Media", "media")}
HOECHSTENS = 50  # entries; older ones drop off the end


def _person(db, handle):
    return namen.display(db.get_person_from_handle(handle)) if handle and db.has_person_handle(handle) else "?"


def titel(db, art, obj):
    """One line that names the object, in the language Gramps runs in."""
    if art == "person":
        return namen.display(obj)
    if art == "family":
        return f"{_person(db, obj.get_father_handle())} ⚭ {_person(db, obj.get_mother_handle())}"
    if art == "event":
        teile = [str(obj.get_type()), get_participant_from_event(db, obj.handle), obj.get_description()]
        return ", ".join(t for t in teile if t)
    if art == "place":
        return orte.display(db, obj)
    if art == "source":
        return obj.get_title()
    if art == "citation":
        quelle = obj.get_reference_handle()
        quelle = db.get_source_from_handle(quelle).get_title() if quelle and db.has_source_handle(quelle) else ""
        return ", ".join(t for t in (quelle, obj.get_page()) if t)
    if art == "repository":
        return obj.get_name()
    if art == "note":
        text = " ".join(obj.get().split())
        return text if len(text) <= 80 else text[:79] + "…"
    return obj.get_description()  # media


class Zeigen:
    def __init__(self, dbid, ordner=None):
        """ordner: where the list is kept (default: <data folder of Gramps>/mobileaccess/<dbid>)."""
        self.ordner = ordner or os.path.join(USER_DATA, "mobileaccess", dbid)
        os.makedirs(self.ordner, exist_ok=True)
        self.datei = os.path.join(self.ordner, "lookat.json")
        self.version, self.eintraege = 0, []
        self.beobachter = []  # called after every change
        if os.path.exists(self.datei):
            try:
                with open(self.datei, encoding="utf-8") as f:
                    d = json.load(f)
                self.version, self.eintraege = int(d["version"]), list(d["items"])
            except (ValueError, KeyError, TypeError):
                pass  # an unreadable list is an empty list: nothing of the tree depends on it

    def _geaendert(self):
        from vorschlaege import _sicher_schreiben
        self.version += 1
        _sicher_schreiben(self.datei, json.dumps({"version": self.version, "items": self.eintraege}, indent=1))
        for b in self.beobachter:
            b()

    def hinzu(self, db, art, handle):
        """Puts an object on top of the list; one that is on it already moves up. -> False if it does not exist."""
        if art not in ARTEN or not handle or not getattr(db, f"has_{ARTEN[art][1]}_handle")(handle):
            return False
        self.eintraege = [e for e in self.eintraege if (e["object_type"], e["handle"]) != (art, handle)]
        self.eintraege.insert(0, {"id": uuid.uuid4().hex, "object_type": art, "handle": handle,
                                  "added": int(time.time())})
        del self.eintraege[HOECHSTENS:]
        self._geaendert()
        return True

    def entfernen(self, eid):
        vorher = len(self.eintraege)
        self.eintraege = [e for e in self.eintraege if e["id"] != eid]
        if len(self.eintraege) != vorher:
            self._geaendert()

    def leeren(self):
        if self.eintraege:
            self.eintraege = []
            self._geaendert()

    def liste(self, db):
        """The entries with name and Gramps ID, newest first. Objects deleted from the tree are left out."""
        aus = []
        for e in self.eintraege:
            name = ARTEN[e["object_type"]][1]
            if getattr(db, f"has_{name}_handle")(e["handle"]):
                obj = getattr(db, f"get_{name}_from_handle")(e["handle"])
                aus.append(dict(e, gramps_id=obj.gramps_id, title=titel(db, e["object_type"], obj)))
        return aus

    def antwort(self, db):
        return {"version": self.version, "items": self.liste(db)}
