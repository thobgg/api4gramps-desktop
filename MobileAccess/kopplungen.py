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
Paired phones: a phone stays signed in across restarts of Gramps, without any token stored in plain text.

Modelled on Gramps Web (gramps_webapi/config.py: access token 15 minutes, refresh token) and on RFC 9700
(OAuth 2.0 Security Best Current Practice), section 4.14.2: refresh tokens should expire after a period of
inactivity, and the server may revoke them.

- Pairing with the one-time code gives an access token (15 minutes, kept in memory only) and a refresh token.
- Of the refresh token only its SHA-256 hash is stored (kopplungen.json in the data folder of the family tree).
  The token itself is 256 random bits, so a fast hash suffices; whoever reads the file cannot sign in with it.
- A refresh token expires when unused for 90 days. "Disconnect" removes it at once; the access tokens issued
  for it stop working with it.
"""
import hashlib
import json
import os
import re
import secrets
import time

from vorschlaege import _sicher_schreiben

ZUGANG_SEKUNDEN = 15 * 60          # like Gramps Web (JWT_ACCESS_TOKEN_EXPIRES)
UNBENUTZT_SEKUNDEN = 90 * 86400    # RFC 9700 4.14.2: expire after inactivity; length is the server's choice
KENNUNG = re.compile(r"[A-Za-z0-9-]{8,64}")  # device id of gwAnd: letters, digits, hyphens (a UUID)
ZULETZT_SPEICHERN_SEKUNDEN = 3600  # "last used" is written at most hourly (refresh runs every 15 minutes)


def _hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Kopplungen:
    def __init__(self, ordner=None, jetzt=time.time):
        """ordner=None: nothing is stored (only for the stand-alone server without a folder)."""
        self.jetzt = jetzt
        self.datei = os.path.join(ordner, "kopplungen.json") if ordner else None
        self.alle = []
        if self.datei and os.path.exists(self.datei):
            with open(self.datei, encoding="utf-8") as f:
                self.alle = json.load(f)
        self.zugaenge = {}  # hash of access token -> (pairing id, valid until); memory only
        self.beobachter = []
        self._abgelaufene_entfernen()

    # ── storage ─────────────────────────────────────────────────────────
    def _speichern(self):
        if self.datei:
            os.makedirs(os.path.dirname(self.datei), exist_ok=True)
            _sicher_schreiben(self.datei, json.dumps(self.alle, ensure_ascii=False, indent=1))
        for b in self.beobachter:
            b()

    def _abgelaufene_entfernen(self):
        grenze = self.jetzt() - UNBENUTZT_SEKUNDEN
        bleiben = [k for k in self.alle if k["zuletzt"] >= grenze]
        if len(bleiben) != len(self.alle):
            self.alle = bleiben
            self._speichern()

    def _zugang(self, k):
        t = secrets.token_urlsafe(32)
        self.zugaenge[_hash(t)] = (k["id"], self.jetzt() + ZUGANG_SEKUNDEN)
        return t

    def _finden(self, refresh):
        h = _hash(refresh or "")
        return next((k for k in self.alle if secrets.compare_digest(k["hash"], h)), None)

    # ── use ─────────────────────────────────────────────────────────────
    def koppeln(self, geraet, kennung=None):
        """
        After a correct one-time code: -> (access token, refresh token). `kennung` is the random id gwAnd creates once
        per installation (header X-Device-Id): a phone that pairs again replaces its earlier entry instead of adding
        another one. Without a usable id every pairing is an entry of its own, as before.
        """
        jetzt = self.jetzt()
        refresh = secrets.token_urlsafe(32)
        k = {"id": secrets.token_hex(8), "hash": _hash(refresh), "geraet": (geraet or "")[:100],
             "gekoppelt": jetzt, "zuletzt": jetzt}
        if isinstance(kennung, str) and KENNUNG.fullmatch(kennung):
            k["kennung"] = kennung
            alt = {a["id"] for a in self.alle if a.get("kennung") == kennung}
            self.alle = [a for a in self.alle if a["id"] not in alt]
            self.zugaenge = {h: e for h, e in self.zugaenge.items() if e[0] not in alt}
        self.alle.append(k)
        self._speichern()
        return self._zugang(k), refresh

    def erneuern(self, refresh):
        """-> new access token, or None if the refresh token is unknown, disconnected or expired."""
        self._abgelaufene_entfernen()
        k = self._finden(refresh)
        if k is None:
            return None
        if self.jetzt() - k["zuletzt"] >= ZULETZT_SPEICHERN_SEKUNDEN:
            k["zuletzt"] = self.jetzt()
            self._speichern()
        return self._zugang(k)

    def zugang_gilt(self, access):
        h = _hash(access or "")
        eintrag = self.zugaenge.get(h)
        if eintrag is None:
            return False
        kid, bis = eintrag
        if bis < self.jetzt() or not any(k["id"] == kid for k in self.alle):
            del self.zugaenge[h]
            return False
        return True

    def trennen(self, kid):
        self.alle = [k for k in self.alle if k["id"] != kid]
        self.zugaenge = {h: e for h, e in self.zugaenge.items() if e[0] != kid}
        self._speichern()

    def alle_trennen(self):
        self.alle = []
        self.zugaenge = {}
        self._speichern()
