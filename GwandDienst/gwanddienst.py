"""
gwAnd-Dienst als Gramplet (Prototyp). Der HTTP-Server läuft in einem eigenen Thread; jede Anfrage wird mit
GLib.idle_add im Hauptthread von Gramps gegen den geöffneten Baum (self.dbstate.db) beantwortet. Gramps Desktop
bleibt damit der einzige, der den Baum öffnet; keine zweite Verbindung, keine Sperrfrage.
"""
import http.server
import json
import os
import secrets
import sys
import threading

from gi.repository import GLib, Gtk

from gramps.gen.plug import Gramplet

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))  # gwand_dienst.py liegt daneben
from gwand_dienst import Dienst, Fehler  # noqa: E402
from vorschlaege import Abgelehnt, Vorschlaege  # noqa: E402

PORT = 5059


class GwandDienstGramplet(Gramplet):
    def init(self):
        self.server = None
        self.code = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        # Schalter statt Umschaltknopf: Ein/Aus ist auf einen Blick zu sehen, auch wenn der Dienst nicht per Klick startete
        zeile = Gtk.Box(spacing=12)
        self.knopf = Gtk.Switch()
        self.knopf.set_valign(Gtk.Align.CENTER)
        self.knopf.connect("notify::active", self.umschalten)
        self.zustand = Gtk.Label(xalign=0)
        zeile.pack_start(self.knopf, False, False, 0)
        zeile.pack_start(self.zustand, False, False, 0)
        self.info = Gtk.Label(label="", xalign=0)
        self.info.set_line_wrap(True)
        self.info.set_selectable(True)
        box.pack_start(zeile, False, False, 0)
        box.pack_start(self.info, False, False, 0)
        box.pack_start(Gtk.Label(label="Vorschläge vom Handy (werden erst nach „Übernehmen“ gespeichert):",
                                 xalign=0), False, False, 0)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        box.pack_start(self.listbox, False, False, 0)
        self.meldung = Gtk.Label(label="", xalign=0)
        self.meldung.set_line_wrap(True)
        box.pack_start(self.meldung, False, False, 0)
        self.vorschlaege = None
        self.box = box
        self.gui.get_container_widget().remove(self.gui.textview)
        self.gui.get_container_widget().add(box)
        box.show_all()
        self.zeige_zustand(False)

    # ── Ein/Aus ─────────────────────────────────────────────────────────
    def zeige_zustand(self, an):
        if an:
            self.zustand.set_markup("<b>Für gwAnd freigegeben</b>")
        else:
            self.zustand.set_text("Für gwAnd freigeben (aus)")
            self.info.set_text("gwAnd kann nicht zugreifen.")

    def umschalten(self, knopf, _pspec=None):
        if knopf.get_active():
            self.starten()
        else:
            self.stoppen()

    def starten(self):
        db = self.dbstate.db
        if not db.is_open():
            self.knopf.set_active(False)
            self.info.set_text("Kein Stammbaum geöffnet.")
            return
        self.code = secrets.token_urlsafe(12)
        # Prototyp: Code für den Test auch in eine Datei (nur für den Besitzer lesbar)
        pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "code.txt")
        with open(os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write(self.code)
        self.vorschlaege = Vorschlaege(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                    f"vorschlaege-{db.get_dbid()}.json"))
        self.vorschlaege.beobachter.append(self.liste_neu)
        self.liste_neu()
        self.dienst = Dienst(db, self.code, db.get_dbname(), self.vorschlaege)
        gramplet = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _bearbeiten(self):
                laenge = int(self.headers.get("Content-Length") or 0)
                rumpf = self.rfile.read(laenge) if laenge else b""
                status, obj, kopf = gramplet.im_hauptthread(self.command, self.path, dict(self.headers), rumpf)
                daten = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(daten)))
                for k, v in kopf.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(daten)

            do_GET = do_POST = do_PUT = do_DELETE = _bearbeiten

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.zeige_zustand(True)
        self.info.set_text(f"An: http://127.0.0.1:{PORT}\nCode für gwAnd (als Passwort): {self.code}")

    # ── Vorschlagsliste ─────────────────────────────────────────────────
    def liste_neu(self):
        for kind in self.listbox.get_children():
            self.listbox.remove(kind)
        for v in (self.vorschlaege.liste if self.vorschlaege else []):
            zeile = Gtk.Box(spacing=6)
            text = Gtk.Label(label=f"{v['zeit']}  {Vorschlaege.beschreibung(v)}", xalign=0)
            text.set_line_wrap(True)
            ja = Gtk.Button(label="Übernehmen")
            ja.connect("clicked", self.uebernehmen, v["id"])
            nein = Gtk.Button(label="Verwerfen")
            nein.connect("clicked", self.verwerfen, v["id"])
            zeile.pack_start(text, True, True, 0)
            zeile.pack_start(ja, False, False, 0)
            zeile.pack_start(nein, False, False, 0)
            self.listbox.add(zeile)
        self.listbox.show_all()

    def uebernehmen(self, _knopf, vid):
        try:
            gid = self.vorschlaege.uebernehmen(self.dbstate.db, vid)
            self.meldung.set_text(f"Übernommen als {gid}. Rückgängig: Bearbeiten › Rückgängig.")
        except Abgelehnt as e:
            self.meldung.set_text(f"Nicht übernommen: {e}")

    def verwerfen(self, _knopf, vid):
        self.vorschlaege.verwerfen(vid)
        self.meldung.set_text("Vorschlag verworfen.")

    def stoppen(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        self.zeige_zustand(False)

    def on_unload(self):
        self.stoppen()

    def db_changed(self):
        # anderer Baum geöffnet oder geschlossen: sicherheitshalber ausschalten
        if self.server:
            self.knopf.set_active(False)
        # Prototyp-Test ohne Klick: mit GWAND_AUTOSTART=1 nach dem Öffnen eines Baums einschalten
        if os.environ.get("GWAND_AUTOSTART") and self.dbstate.db.is_open():
            self.knopf.set_active(True)

    # ── Anfrage im Hauptthread ──────────────────────────────────────────
    def im_hauptthread(self, methode, pfad, kopf, rumpf):
        fertig = threading.Event()
        ergebnis = {}

        def ausfuehren():
            try:
                if not self.dbstate.db.is_open():
                    raise Fehler(503, "Kein Stammbaum geöffnet")
                self.dienst.db = self.dbstate.db
                ergebnis["r"] = self.dienst.bearbeite(methode, pfad, kopf, rumpf)
            except Fehler as e:
                ergebnis["r"] = (e.status, {"error": {"code": e.status, "message": e.text}}, {})
            except Exception as e:  # Prototyp
                import traceback
                traceback.print_exc()
                ergebnis["r"] = (500, {"error": {"code": 500, "message": repr(e)}}, {})
            fertig.set()
            return False

        GLib.idle_add(ausfuehren)
        if not fertig.wait(30):
            return 504, {"error": {"code": 504, "message": "Gramps antwortet nicht"}}, {}
        return ergebnis["r"]
