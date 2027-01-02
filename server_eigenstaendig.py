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
Prototyp ohne Gramps-Oberfläche: öffnet einen Baum und beantwortet gwAnd. Alle Datenbankzugriffe laufen in EINEM
Thread (wie später im Hauptthread von Gramps Desktop); der HTTP-Server reicht Anfragen über eine Warteschlange weiter.

Aufruf: GRAMPSHOME=... python3 server_eigenstaendig.py <Baumname> <Passwortdatei> [port] [Vorschlagsordner]
"""
import http.server
import json
import os
import queue
import signal
import sys
import threading

from gramps.gen.db.utils import open_database

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "MobileAccess"))
from webapi import Dienst, Fehler, WARTEZEIT_SEKUNDEN, rumpf_lesen  # noqa: E402
from vorschlaege import Vorschlaege  # noqa: E402
from kopplungen import Kopplungen  # noqa: E402

baum, passdatei = sys.argv[1], sys.argv[2]
port = int(sys.argv[3]) if len(sys.argv) > 3 else 5059
auftraege = queue.Queue()


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = WARTEZEIT_SEKUNDEN  # a connection that sends nothing is closed

    def _bearbeiten(self):
        try:
            rumpf = rumpf_lesen(self.headers, self.rfile, self.path)
        except Fehler as e:  # too large or unusable: answer without reading it, then close
            self.close_connection = True
            status, obj, kopf = e.status, {"error": {"code": e.status, "message": e.text}}, {}
        else:
            antwort = queue.Queue(maxsize=1)
            auftraege.put((self.command, self.path, dict(self.headers), rumpf, antwort))
            status, obj, kopf = antwort.get()
        kopf = dict(kopf)
        if isinstance(obj, (bytes, bytearray)):  # pictures and files
            daten, art = bytes(obj), kopf.pop("Content-Type", "application/octet-stream")
        else:
            daten, art = json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json"
        self.send_response(status)
        self.send_header("Content-Type", art)
        self.send_header("Content-Length", str(len(daten)))
        for k, v in kopf.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(daten)

    do_GET = do_POST = do_PUT = do_DELETE = _bearbeiten

    def log_message(self, fmt, *args):
        sys.stderr.write(f"{self.command} {self.path[:150]} {args[1] if len(args) > 1 else ''}\n")


server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

db = open_database(baum)
if db is None:
    sys.exit(f"Baum '{baum}' nicht gefunden oder gesperrt (in Gramps Desktop geöffnet?)")
signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))  # sauber schließen, Sperre entfernen
vorschlaege = Vorschlaege(db.get_dbid(), ordner=sys.argv[4]) if len(sys.argv) > 4 else None
kopplungen = Kopplungen(sys.argv[4]) if len(sys.argv) > 4 else None
dienst = Dienst(db, open(passdatei).read().strip(), baum, vorschlaege, kopplungen)
print(f"Mobile Access für '{baum}' auf http://127.0.0.1:{port}", file=sys.stderr)
try:
    while True:
        methode, pfad, kopf, rumpf, antwort = auftraege.get()
        try:
            antwort.put(dienst.bearbeite(methode, pfad, kopf, rumpf))
        except Fehler as e:
            antwort.put((e.status, {"error": {"code": e.status, "message": e.text}}, {}))
        except Exception as e:  # Prototyp: Fehler sichtbar machen statt abbrechen
            import traceback
            traceback.print_exc()
            antwort.put((500, {"error": {"code": 500, "message": repr(e)}}, {}))
finally:
    db.close()
