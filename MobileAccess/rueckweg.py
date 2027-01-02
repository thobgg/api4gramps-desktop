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
Rückweg vom JSON der API (wie gwAnd es liest und zurückschickt) in die Objektform von Gramps.

Die API-Form unterscheidet sich von object_to_dict nur in drei Punkten (siehe webapi._api_form): "_class" fehlt,
Arten (EventType, NameType, …) stehen als englischer XML-Name statt {value, string}, und Date hat zusätzlich "year".
Welche Klasse an welcher Stelle steht, verrät das Schema, das jede Gramps-Klasse selbst mitbringt (get_schema).

Sicherheitsregel: Ein Feld wird nur geschrieben, wenn sich sein heutiger Inhalt in Gramps verlustfrei hin und zurück
wandeln lässt (vollstaendig_umkehrbar). Sonst lehnt das Gramplet die Änderung ab, statt etwas zu verfälschen.
"""
import gramps.gen.lib as glib
from gramps.gen.lib.json_utils import object_to_dict


class NichtUmkehrbar(Exception):
    pass


def _klasse(schema):
    enum = (schema.get("properties", {}).get("_class") or {}).get("enum")
    return enum[0] if enum else None


def _art(name, wert):
    """'Birth' -> {'_class': 'EventType', 'value': 12, 'string': ''}; eigene Arten bleiben als Text erhalten."""
    if isinstance(wert, dict):  # gwAnd darf auch die Gramps-Form schicken (z. B. AttributeType beim Alter)
        return {"_class": name, "value": wert["value"], "string": wert.get("string", "")}
    t = getattr(glib, name)()
    t.set_from_xml_str(wert)
    return object_to_dict(t)


def _vorlage(name):
    """Vollständige Objektform einer leeren Instanz, damit fehlende Felder ihre Gramps-Vorgabe bekommen."""
    return object_to_dict(getattr(glib, name)())


def zurueck(wert, schema):
    """API-Form -> Gramps-Objektform anhand des Schemas."""
    typ = schema.get("type")
    if isinstance(typ, list):
        typ = next((t for t in typ if t != "null"), None)
    name = _klasse(schema)
    if name:
        props = schema.get("properties", {})
        if name.endswith("Type") and "value" in props and "string" in props:
            return _art(name, wert)
        if not isinstance(wert, dict):
            raise NichtUmkehrbar(f"{name}: {type(wert).__name__}")
        aus = _vorlage(name)
        for k, v in wert.items():
            if k == "_class" or k not in props:
                continue  # z. B. "year" an Date oder "profile"/"extended": nur zum Lesen
            aus[k] = zurueck(v, props[k])
        if name == "MediaRef" and aus.get("rect") == []:
            aus["rect"] = None  # the API shows "no region" as an empty list (webapi._api_form), Gramps keeps None
        if name == "Date":
            # gwAnd schickt sortval 0 (die Gramps Web API rechnet nach); ohne Sortierwert gälte das Datum in Gramps
            # als leer (Sortierung, Filter). Daher aus dem Datum selbst berechnen, wie Gramps es beim Bearbeiten tut.
            from gramps.gen.lib.json_utils import data_to_object
            d = data_to_object(dict(aus))
            d.recalc_sort_value()
            aus["sortval"] = d.sortval
        return aus
    if typ == "array" and isinstance(wert, (list, tuple)):
        items = schema.get("items", {})
        return [zurueck(x, items) for x in wert]
    return wert


def schema_von(klasse):
    return getattr(glib, klasse).get_schema()


def vollstaendig_umkehrbar(obj, api_form):
    """True, wenn api_form(obj) über zurueck() wieder genau object_to_dict(obj) ergibt."""
    schema = obj.__class__.get_schema()
    return _gleich(zurueck(api_form, schema), object_to_dict(obj))


def _gleich(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_gleich(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_gleich(x, y) for x, y in zip(a, b))
    return a == b


gleich = _gleich
