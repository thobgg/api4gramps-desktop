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
Mobile Access als Gramplet (Vorschau). Der HTTP-Server läuft in einem eigenen Thread; jede Anfrage wird mit
GLib.idle_add im Hauptthread von Gramps gegen den geöffneten Baum (self.dbstate.db) beantwortet. Gramps Desktop
bleibt damit der einzige, der den Baum öffnet; keine zweite Verbindung, keine Sperrfrage.
"""
import http.server
import json
import os
import secrets
import sys
import threading
import time
import urllib.parse

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from gramps.gen.config import config
from gramps.gen.const import USER_DATA
from gramps.gen.plug import Gramplet

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))  # webapi.py liegt daneben
from webapi import Dienst, Fehler, WARTEZEIT_SEKUNDEN, fassung, rumpf_lesen  # noqa: E402
from kopplungen import Kopplungen  # noqa: E402
from netz import adressen  # noqa: E402
from vorschlaege import Abgelehnt, Vorschlaege  # noqa: E402
from zeigen import ARTEN as ZEIG_ARTEN, Zeigen, titel as zeig_titel  # noqa: E402
from uebersetzung import _  # noqa: E402

# Einstellungen (Gramps legt MobileAccess.ini im Plugin-Ordner an)
CONFIG = config.register_manager("MobileAccess")
CONFIG.register("netz.port", 5059)
CONFIG.load()


def qr_matrix(text):
    """
    QR-Code als Liste von Zeilen (True = schwarz), ohne Rand. Ein installiertes Paket qrcode hat Vorrang; sonst die
    mitgelieferte Fassung (python-qrcode 8.2, BSD-3-Clause, mitgeliefert/qrcode/LICENSE), etwa unter Windows, wo
    Gramps es nicht mitbringt. None nur, wenn beides fehlt.
    """
    try:
        import qrcode
    except ImportError:
        sys.path.append(os.path.join(os.path.dirname(os.path.realpath(__file__)), "mitgeliefert"))
        try:
            import qrcode
        except ImportError:
            return None
    q = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
    q.add_data(text)
    q.make(fit=True)
    return q.get_matrix()


class MobileAccessGramplet(Gramplet):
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
        # Port: nur bei ausgeschaltetem Dienst änderbar, gilt beim nächsten Einschalten. Freigegeben wird immer fürs
        # Heimnetz; ohne Einmal-Code kommt niemand hinein. Nur für Tests per USB: MOBILEACCESS_NUR_LOKAL=1 (127.0.0.1).
        netz = Gtk.Box(spacing=12)
        self.port = Gtk.SpinButton.new_with_range(1024, 65535, 1)
        self.port.set_value(CONFIG.get("netz.port"))
        self.port.connect("value-changed", self.einstellung_geaendert)
        version = Gtk.Label(label=_("Version {version}").format(version=fassung()))
        version.get_style_context().add_class("dim-label")
        netz.pack_start(version, False, False, 0)
        netz.pack_start(Gtk.Label(label=_("Port")), False, False, 0)
        netz.pack_start(self.port, False, False, 0)
        # QR-Code zum Koppeln: gwAnd per Handykamera scannen statt Adresse und Code abzutippen
        self.qr = Gtk.DrawingArea()
        self.qr.set_size_request(0, 0)
        self.qr.connect("draw", self.qr_zeichnen)
        self.qr_matrix = None
        self.info = Gtk.Label(label="", xalign=0)
        self.info.set_line_wrap(True)
        self.info.set_selectable(True)
        # Platz sparen: Port in derselben Zeile wie der Schalter, QR-Code links und die Hinweise rechts daneben
        zeile.pack_end(netz, False, False, 0)
        kopplung = Gtk.Box(spacing=12)
        self.qr.set_valign(Gtk.Align.START)
        self.info.set_valign(Gtk.Align.START)
        # Adresse für das Handy: nur sichtbar, wenn der Computer mehrere Netze hat (Kabel und WLAN, Tethering, VPN).
        # Der QR-Code kann nur eine Adresse tragen; die Vorgabe ist die der Standardroute.
        self.adresswahl = Gtk.ComboBoxText()
        self.adresswahl.connect("changed", self.adresse_gewaehlt)
        self.adresszeile = Gtk.Box(spacing=6)
        self.adresszeile.pack_start(Gtk.Label(label=_("Address for the phone:"), xalign=0), False, False, 0)
        self.adresszeile.pack_start(self.adresswahl, False, False, 0)
        self.adresszeile.show_all()  # Inhalt sichtbar; ob die Zeile erscheint, entscheidet adressen_pruefen
        self.adresszeile.set_no_show_all(True)
        self.adresszeile.hide()
        self._adressen = []
        self._adresse = None
        rechts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        rechts.set_valign(Gtk.Align.START)
        rechts.pack_start(self.info, False, False, 0)
        rechts.pack_start(self.adresszeile, False, False, 0)
        kopplung.pack_start(self.qr, False, False, 0)
        kopplung.pack_start(rechts, True, True, 0)
        box.pack_start(zeile, False, False, 0)
        box.pack_start(kopplung, False, False, 0)
        # Paired phones: stay signed in across restarts of Gramps; here they can be disconnected, also while off
        self.geraete = Gtk.Expander()
        self.geraetebox = Gtk.ListBox()
        self.geraetebox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.geraete.add(self.geraetebox)
        self.geraete.connect("notify::expanded", lambda *a: GLib.idle_add(self.platz_anpassen))
        box.pack_start(self.geraete, False, False, 0)
        self.kopplungen = None
        self._kopplungen_dbid = None
        box.pack_start(Gtk.Label(label=_("Proposals from the phone (saved only after \"Accept\"):"),
                                 xalign=0), False, False, 0)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        box.pack_start(self.listbox, False, False, 0)
        # Verlauf: übernommene, verworfene und zurückgeholte Vorschläge; nichts verschwindet stillschweigend
        self.verlauf = Gtk.Expander(label=_("History"))
        self.verlaufbox = Gtk.ListBox()
        self.verlaufbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.verlauf.add(self.verlaufbox)
        self.verlauf.connect("notify::expanded", lambda *a: GLib.idle_add(self.platz_anpassen))
        box.pack_start(self.verlauf, False, False, 0)
        # "Look at this": entries of the tree that the user puts on a list for the phone; changes nothing in the tree
        self.zeigen = None
        self._zeigen_dbid = None
        self.zeigrahmen = Gtk.Expander()
        zeigbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        knoepfe = Gtk.Box(spacing=6)
        self.zeigknopf = Gtk.Button(label=_("Add what is selected in Gramps …"))
        self.zeigknopf.connect("clicked", self.zeigen_waehlen)
        self.zeigleeren = Gtk.Button(label=_("Clear list"))
        self.zeigleeren.connect("clicked", lambda *_a: self.zeigen and self.zeigen.leeren())
        knoepfe.pack_start(self.zeigknopf, False, False, 0)
        knoepfe.pack_start(self.zeigleeren, False, False, 0)
        self.zeigliste = Gtk.ListBox()
        self.zeigliste.set_selection_mode(Gtk.SelectionMode.NONE)
        zeigbox.pack_start(knoepfe, False, False, 0)
        zeigbox.pack_start(self.zeigliste, False, False, 0)
        self.zeigrahmen.add(zeigbox)
        self.zeigrahmen.connect("notify::expanded", lambda *a: GLib.idle_add(self.platz_anpassen))
        box.pack_start(self.zeigrahmen, False, False, 0)
        self.meldung = Gtk.Label(label="", xalign=0)
        self.meldung.set_line_wrap(True)
        box.pack_start(self.meldung, False, False, 0)
        self.vorschlaege = None
        self.box = box
        self._breite = 0
        box.connect("size-allocate", self.breite_geaendert)
        self.gui.get_container_widget().remove(self.gui.textview)
        self.gui.get_container_widget().add(box)
        box.show_all()
        self.zeige_zustand(False)
        self.baum_pruefen()

    # ── Platz ───────────────────────────────────────────────────────────
    def breite_geaendert(self, _widget, rect):
        if rect.width != self._breite:
            self._breite = rect.width
            GLib.idle_add(self.platz_anpassen)

    def platz_anpassen(self):
        """
        Die Übersicht merkt sich die Höhe jedes Gramplets (Vorgabe 200) und nimmt beim Start den gespeicherten Wert.
        Damit nichts abgeschnitten wird, misst das Gramplet seinen Inhalt und wird bei Bedarf größer, nie kleiner.
        """
        try:
            breite = self.box.get_allocated_width()
            if breite < 50 or getattr(self.gui, "gstate", "") == "detached" or not hasattr(self.gui, "set_height"):
                return False
            noetig = self.box.get_preferred_height_for_width(breite)[1] + 16
            if self.gui.get_height() < noetig:
                self.gui.set_height(noetig)
        except Exception:  # Größe ist Komfort; nie das Gramplet daran scheitern lassen
            pass
        return False

    def baum_pruefen(self):
        """Ohne geöffneten Stammbaum gibt es nichts freizugeben: Schalter ausgegraut, Hinweis statt stillem Zurückspringen."""
        offen = self.dbstate.db is not None and self.dbstate.db.is_open()
        self.knopf.set_sensitive(offen)
        if not offen:
            self.info.set_markup("<b>%s</b>" % _("Open a family tree first."))
        elif self.server is None:
            self.info.set_text(_("gwAnd has no access."))  # sonst bliebe der Hinweis von vor dem Öffnen stehen
        self.kopplungen_laden()
        self.zeigen_laden()

    # ── "Look at this" ──────────────────────────────────────────────────
    def zeigen_laden(self):
        """The list belongs to the family tree, like the proposals; it can be filled while sharing is off."""
        db = self.dbstate.db
        dbid = db.get_dbid() if db is not None and db.is_open() else None
        if dbid != self._zeigen_dbid:
            self._zeigen_dbid = dbid
            self.zeigen = Zeigen(dbid) if dbid else None
            if self.zeigen:
                self.zeigen.beobachter.append(self.zeigen_neu)
            if getattr(self, "dienst", None) is not None:
                self.dienst.zeigen = self.zeigen
        self.zeigen_neu()

    def zeig_arten(self):
        """Kind -> its name in the language of Gramps."""
        return {"person": _("Person"), "family": _("Family"), "event": _("Event"), "place": _("Place"),
                "source": _("Source"), "citation": _("Citation"), "repository": _("Repository"), "note": _("Note"),
                "media": _("Media")}

    def zeigen_aktive(self):
        """[(kind, handle, title)]: what is the active entry of each kind in Gramps right now."""
        db, aus = self.dbstate.db, []
        if db is None or not db.is_open():
            return aus
        for art, (nav, name) in ZEIG_ARTEN.items():
            try:
                handle = self.uistate.get_active(nav)
            except Exception:  # a kind Gramps keeps no history for
                handle = None
            if handle and getattr(db, f"has_{name}_handle")(handle):
                aus.append((art, handle, zeig_titel(db, art, getattr(db, f"get_{name}_from_handle")(handle))))
        return aus

    def zeigen_waehlen(self, knopf):
        """Menu of the entries selected in Gramps, one for each kind; choosing one puts it on the list."""
        menue = Gtk.Menu()
        namen_ = self.zeig_arten()
        aktive = self.zeigen_aktive()
        for art, handle, text in aktive:
            punkt = Gtk.MenuItem(label=f"{namen_[art]}: {text}")
            punkt.connect("activate", lambda _p, a=art, h=handle: self.zeigen.hinzu(self.dbstate.db, a, h))
            menue.append(punkt)
        if not aktive:
            leer = Gtk.MenuItem(label=_("Nothing is selected in Gramps yet."))
            leer.set_sensitive(False)
            menue.append(leer)
        menue.show_all()
        self._zeigmenue = menue  # keeps it alive while it is open
        menue.attach_to_widget(knopf, None)
        menue.popup_at_widget(knopf, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)  # below the button

    def zeigen_neu(self):
        for kind in self.zeigliste.get_children():
            self.zeigliste.remove(kind)
        z, db = self.zeigen, self.dbstate.db
        eintraege = z.liste(db) if z and db is not None and db.is_open() else []
        self.zeigrahmen.set_label(_("Look at this: shown on the phone ({count})").format(count=len(eintraege)))
        namen_ = self.zeig_arten()
        for e in eintraege:
            zeile = Gtk.Box(spacing=6)
            text = Gtk.Label(label=f"{namen_[e['object_type']]}: {e['title']} ({e['gramps_id']})", xalign=0)
            text.set_line_wrap(True)
            zeile.pack_start(text, True, True, 0)
            weg = Gtk.Button(label=_("Remove"))
            weg.set_valign(Gtk.Align.CENTER)
            weg.connect("clicked", lambda _k, eid=e["id"]: self.zeigen.entfernen(eid))
            zeile.pack_end(weg, False, False, 0)
            self.zeigliste.add(zeile)
        self.zeigleeren.set_sensitive(bool(eintraege))
        self.zeigrahmen.set_visible(z is not None)
        self.zeigliste.show_all()
        GLib.idle_add(self.platz_anpassen)
        return False

    # ── Paired phones ───────────────────────────────────────────────────
    def kopplungen_laden(self):
        """Pairings belong to the family tree: data folder of Gramps, next to the proposals."""
        db = self.dbstate.db
        dbid = db.get_dbid() if db is not None and db.is_open() else None
        if dbid != self._kopplungen_dbid:
            self._kopplungen_dbid = dbid
            self.kopplungen = Kopplungen(os.path.join(USER_DATA, "mobileaccess", dbid)) if dbid else None
            if self.kopplungen:
                self.kopplungen.beobachter.append(lambda: GLib.idle_add(self.geraete_neu))
        self.geraete_neu()

    def geraete_neu(self):
        for kind in self.geraetebox.get_children():
            self.geraetebox.remove(kind)
        k = self.kopplungen
        alle = k.alle if k else []
        self.geraete.set_label(_("Paired phones ({count})").format(count=len(alle)))
        if not alle:
            self.geraetebox.add(Gtk.Label(label=_("No phone paired."), xalign=0))
        for e in alle:
            zeile = Gtk.Box(spacing=6)
            text = Gtk.Label(xalign=0)
            text.set_line_wrap(True)
            text.set_text(_("{device}, paired {paired}, last used {used}").format(
                device=e["geraet"] or _("unknown device"), paired=self._zeit(e["gekoppelt"]),
                used=self._zeit(e["zuletzt"])))
            zeile.pack_start(text, True, True, 0)
            knopf = Gtk.Button(label=_("Disconnect"))
            knopf.set_valign(Gtk.Align.CENTER)
            knopf.connect("clicked", self.trennen, e["id"])
            zeile.pack_end(knopf, False, False, 0)
            self.geraetebox.add(zeile)
        if len(alle) > 1:
            zeile = Gtk.Box()
            knopf = Gtk.Button(label=_("Disconnect all"))
            knopf.connect("clicked", self.trennen, None)
            zeile.pack_end(knopf, False, False, 0)
            self.geraetebox.add(zeile)
        self.geraete.set_visible(k is not None)
        self.geraetebox.show_all()
        GLib.idle_add(self.platz_anpassen)
        return False

    @staticmethod
    def _zeit(t):
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))

    def trennen(self, _knopf, kid):
        if kid is None:
            self.kopplungen.alle_trennen()
        else:
            self.kopplungen.trennen(kid)
        self.meldung.set_text(_("Disconnected. To use gwAnd again, pair the phone again."))

    # ── Einstellungen ───────────────────────────────────────────────────
    def einstellung_geaendert(self, *_):
        CONFIG.set("netz.port", self.port.get_value_as_int())
        CONFIG.save()

    # ── Kopplung ────────────────────────────────────────────────────────
    def adressen_pruefen(self):
        """
        Läuft, solange freigegeben ist: Netze kommen und gehen (Tethering eingesteckt, WLAN gewechselt). Die Auswahl
        bleibt, solange es die gewählte Adresse noch gibt; sonst gilt wieder die der Standardroute.
        """
        if self.server is None:
            return False  # beendet den Zeitgeber
        neu = adressen() if self.im_lan else [("127.0.0.1", "")]
        if neu != self._adressen:
            self._adressen = neu
            if self._adresse not in [a for a, _n in neu]:
                self._adresse = neu[0][0]
            self.adresswahl.handler_block_by_func(self.adresse_gewaehlt)
            self.adresswahl.remove_all()
            for a, name in neu:
                self.adresswahl.append(a, f"{a} ({name})" if name else a)
            self.adresswahl.set_active_id(self._adresse)
            self.adresswahl.handler_unblock_by_func(self.adresse_gewaehlt)
            self.adresszeile.set_visible(len(neu) > 1)
            self.kopplung_zeigen()
        return True

    def adresse_gewaehlt(self, wahl):
        if wahl.get_active_id() and wahl.get_active_id() != self._adresse:
            self._adresse = wahl.get_active_id()
            self.kopplung_zeigen()

    def kopplung_zeigen(self):
        """QR-Code und Text mit Adresse und aktuellem Code. Der Code gilt für EINE Anmeldung (danach neuer_code)."""
        adresse = f"http://{self._adresse or '127.0.0.1'}:{self.lauscht}"
        link = "https://gwand.bgg-home.de/connect#" + urllib.parse.urlencode(
            {"url": adresse, "code": self.code, "tree": self.dbstate.db.get_dbname()}, quote_via=urllib.parse.quote)
        self.qr_matrix = qr_matrix(link)
        if self.qr_matrix:
            groesse = (len(self.qr_matrix) + 8) * 4
            self.qr.set_size_request(groesse, groesse)
            hinweis = _("Scan with the phone camera, gwAnd will ask for confirmation.")
        else:
            self.qr.set_size_request(0, 0)
            hinweis = _("No QR code: the Python package \"qrcode\" is not installed.")
        self.qr.queue_draw()
        netz = (_("The phone must be able to reach this address, normally by being in the same Wi-Fi network. A "
                  "firewall must allow TCP port {port} from that network. The connection is not encrypted, so use it "
                  "only in your own network.").format(port=self.lauscht)
                if self.im_lan else _("Only this computer: a phone can reach it only via USB (adb reverse)."))
        hand = _("Or by hand: address {address}, user gwand, code (as password) {code}").format(
            address=adresse, code=self.code)
        einmal = _("The code is valid for one login, then a new one appears. A paired phone stays signed in, also "
                   "after restarting Gramps, until you disconnect it or it is unused for 90 days.")
        zeilen = [GLib.markup_escape_text(z) for z in (hinweis, hand, einmal, netz)]
        if self.im_lan:
            zeilen.append("%s <a href=\"%s\">%s</a>" % (
                GLib.markup_escape_text(_("Away from home: connect the phone to your home network with a VPN, for "
                                          "example WireGuard of a FRITZ!Box.")),
                GLib.markup_escape_text(_("https://github.com/thobgg/api4gramps-desktop#away-from-home")),
                GLib.markup_escape_text(_("Instructions"))))
        self.info.set_markup("\n".join(zeilen))
        GLib.idle_add(self.platz_anpassen)

    def neuer_code(self):
        if self.server is None:
            return False
        self.code = secrets.token_urlsafe(12)
        self.dienst.passwort = self.code
        self.code_fuer_test()
        self.kopplung_zeigen()
        return False

    def code_fuer_test(self):
        """Nur für automatische Tests (MOBILEACCESS_CODEDATEI=Pfad): aktuellen Code in eine Datei, nur für den Besitzer lesbar."""
        pfad = os.environ.get("MOBILEACCESS_CODEDATEI")
        if pfad:
            with open(os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
                f.write(self.code)

    def qr_zeichnen(self, _bereich, cr):
        m = self.qr_matrix
        if not m:
            return False
        modul, rand = 4, 4
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(0, 0, (len(m) + 2 * rand) * modul, (len(m) + 2 * rand) * modul)
        cr.fill()
        cr.set_source_rgb(0, 0, 0)
        for y, zeile in enumerate(m):
            for x, an in enumerate(zeile):
                if an:
                    cr.rectangle((x + rand) * modul, (y + rand) * modul, modul, modul)
        cr.fill()
        return False

    def zeige_zustand(self, an):
        self.port.set_sensitive(not an)
        if an:
            self.zustand.set_markup("<b>%s</b>" % _("Shared with gwAnd"))
        else:
            self.zustand.set_text(_("Share with gwAnd (off)"))
            self.info.set_text(_("gwAnd has no access."))
            self.qr_matrix = None
            self.qr.set_size_request(0, 0)
            self.qr.queue_draw()
            self.adresszeile.set_visible(False)
            self._adressen = []

    def umschalten(self, knopf, _pspec=None):
        if knopf.get_active():
            self.starten()
        else:
            self.stoppen()

    def starten(self):
        db = self.dbstate.db
        if not db.is_open():
            self.knopf.set_active(False)
            self.info.set_text(_("No family tree open."))
            return
        self.code = secrets.token_urlsafe(12)
        self.code_fuer_test()
        # Ablage im Datenordner von Gramps je Stammbaum; Vorschläge der Fassung 0.1.0 lagen im Plugin-Ordner
        self.vorschlaege = Vorschlaege(db.get_dbid(), alt_datei=os.path.join(
            os.path.dirname(os.path.abspath(__file__)), f"vorschlaege-{db.get_dbid()}.json"))
        self.vorschlaege.beobachter.append(self.liste_neu)
        self.vorschlaege.editor_offen = self.editor_offen
        self.liste_neu()
        self.kopplungen_laden()
        self.dienst = Dienst(db, self.code, db.get_dbname(), self.vorschlaege, self.kopplungen)
        self.zeigen_laden()
        self.dienst.zeigen = self.zeigen
        if getattr(self, "_signale_db", None) is not db:  # once for each tree: hear of every change
            self._signale_db = db
            for art in ("person", "family", "event", "place", "source", "citation", "repository", "note", "media"):
                for was in ("add", "update", "delete", "rebuild"):
                    self.connect(db, f"{art}-{was}", self.baum_geaendert)
        gramplet = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = WARTEZEIT_SEKUNDEN  # a connection that sends nothing is closed

            def _bearbeiten(self):
                try:
                    rumpf = rumpf_lesen(self.headers, self.rfile, self.path)
                except Fehler as e:  # too large or unusable: answer without reading it, then close
                    self.close_connection = True
                    status, obj, kopf = e.status, {"error": {"code": e.status, "message": e.text}}, {}
                else:
                    status, obj, kopf = gramplet.im_hauptthread(self.command, self.path, dict(self.headers), rumpf)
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

            def log_message(self, *a):
                pass

        self.im_lan = not os.environ.get("MOBILEACCESS_NUR_LOKAL")
        self.lauscht = self.port.get_value_as_int()
        try:
            self.server = http.server.ThreadingHTTPServer(("0.0.0.0" if self.im_lan else "127.0.0.1", self.lauscht),
                                                          Handler)
        except OSError as e:
            self.server = None
            self.knopf.set_active(False)
            self.info.set_text(_("Port {port} cannot be opened ({error}). Choose another port.").format(
                port=self.lauscht, error=e.strerror))
            return
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.zeige_zustand(True)
        self.dienst.nach_anmeldung = lambda: GLib.idle_add(self.neuer_code)
        self.dienst.nach_lesezeichen = self.lesezeichen_neu
        self._adressen, self._adresse = [], None
        self.adressen_pruefen()  # zeigt auch QR-Code und Text
        GLib.timeout_add_seconds(5, self.adressen_pruefen)

    # ── Vorschlagsliste ─────────────────────────────────────────────────
    def baum_geaendert(self, *_):
        """Something in the tree changed: the next search of the phone builds its index again."""
        dienst = getattr(self, "dienst", None)
        if dienst is not None and dienst.suchindex is not None:
            dienst.suchindex.veraltet = True

    def lesezeichen_neu(self):
        """The phone changed the bookmarks: redraw the menu, if the view in front shows bookmarks of people."""
        from gramps.gui.views.bookmarks import PersonBookmarks
        zeichen = getattr(self.uistate.viewmanager.active_page, "bookmarks", None)
        if isinstance(zeichen, PersonBookmarks):
            zeichen.redraw()

    def liste_neu(self):
        for liste in (self.listbox, self.verlaufbox):
            for kind in liste.get_children():
                liste.remove(kind)
        v_alle = self.vorschlaege
        db = self.dbstate.db
        self._hinweise = {}
        for v in (v_alle.liste if v_alle else []):
            grund = v_alle.pruefen(db, v) if db and db.is_open() else None
            dauerhaft = v_alle.pruefen(db, v, mit_editor=False) if grund else None
            self._hinweise[v["id"]] = grund
            zeile = Gtk.Box(spacing=6)
            bild = v_alle.foto_pfad(v)
            if bild:  # a small view of the waiting picture
                try:
                    vorschau = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(bild, 96, 96))
                    vorschau.set_valign(Gtk.Align.START)
                    zeile.pack_start(vorschau, False, False, 0)
                except GLib.Error:
                    pass
            links = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            kopf = Gtk.Label(xalign=0)
            kopf.set_markup("<b>%s</b>  %s" % (GLib.markup_escape_text(v["titel"]), v["zeit"]))
            links.pack_start(kopf, False, False, 0)
            for z in Vorschlaege.zeilen(v):
                text = Gtk.Label(label=z, xalign=0)
                text.set_line_wrap(True)
                links.pack_start(text, False, False, 0)
            if grund:
                warn = Gtk.Label(xalign=0)
                warn.set_line_wrap(True)
                warn.set_markup("<b>%s</b>" % GLib.markup_escape_text(grund))
                links.pack_start(warn, False, False, 0)
            ja = Gtk.Button(label=_("Accept"))
            # Ein offenes Bearbeitungsfenster sperrt nicht dauerhaft: der Klick prüft erneut
            ja.set_sensitive(dauerhaft is None)
            ja.connect("clicked", self.uebernehmen, v["id"])
            nein = Gtk.Button(label=_("Discard"))
            nein.connect("clicked", self.verwerfen, v["id"])
            for k in (ja, nein):
                k.set_valign(Gtk.Align.START)
            zeile.pack_start(links, True, True, 0)
            zeile.pack_start(ja, False, False, 0)
            zeile.pack_start(nein, False, False, 0)
            self.listbox.add(zeile)
        status_text = {"uebernommen": _("accepted"), "verworfen": _("discarded"), "zurueckgeholt": _("reverted"),
                       "zurueckgenommen": _("withdrawn by gwAnd")}
        for v in reversed((v_alle.verlauf if v_alle else [])[-20:]):
            zeile = Gtk.Box(spacing=6)
            text = Gtk.Label(label=f"{v.get('erledigt', '')}  {status_text.get(v['status'], v['status'])}: "
                                   f"{Vorschlaege.beschreibung(v)}", xalign=0)
            text.set_line_wrap(True)
            zeile.pack_start(text, True, True, 0)
            if v["status"] == "uebernommen":
                k = Gtk.Button(label=_("Revert"))
                k.connect("clicked", self.zurueckholen, v["id"])
                zeile.pack_start(k, False, False, 0)
            elif v["status"] == "verworfen":
                k = Gtk.Button(label=_("Restore"))
                k.connect("clicked", self.wiederherstellen, v["id"])
                zeile.pack_start(k, False, False, 0)
            self.verlaufbox.add(zeile)
        self.listbox.show_all()
        self.verlaufbox.show_all()
        if self.vorschlaege and self.vorschlaege.liste and not getattr(self, "_wache", None):
            self._wache = GLib.timeout_add_seconds(3, self.hinweise_pruefen)
        GLib.idle_add(self.platz_anpassen)

    def editor_offen(self, handle):
        """Gramps führt offene Bearbeitungsfenster unter dem Handle des Datensatzes (EditPrimary.build_window_key)."""
        try:
            return self.uistate.gwm.get_item_from_id(handle) is not None
        except Exception:  # ohne Fensterverwaltung (Tests) gilt: keins offen
            return False

    def hinweise_pruefen(self):
        """Hinweise nachführen, etwa wenn ein Bearbeitungsfenster geschlossen oder der Datensatz in Gramps geändert wurde."""
        v_alle, db = self.vorschlaege, self.dbstate.db
        if not v_alle or not v_alle.liste or not db or not db.is_open():
            self._wache = None
            return False
        jetzt = {v["id"]: v_alle.pruefen(db, v) for v in v_alle.liste}
        if jetzt != getattr(self, "_hinweise", {}):
            self._wache = None
            self.liste_neu()  # startet die Wache bei Bedarf neu
            return False
        return True

    def _ausfuehren(self, tun, erfolg):
        try:
            ergebnis = tun()
            self.meldung.set_text(erfolg(ergebnis))
        except Abgelehnt as e:
            self.meldung.set_text(_("Not done: {reason}").format(reason=e))
        self.liste_neu()

    def uebernehmen(self, _knopf, vid):
        self._ausfuehren(lambda: self.vorschlaege.uebernehmen(self.dbstate.db, vid),
                         lambda ids: _("Accepted{ids}. To revert: Edit › Undo or History › Revert.").format(
                             ids=(" (" + ", ".join(ids) + ")") if ids else ""))

    def verwerfen(self, _knopf, vid):
        self._ausfuehren(lambda: self.vorschlaege.verwerfen(vid),
                         lambda _r: _("Proposal discarded. It stays in the history and can be restored."))

    def wiederherstellen(self, _knopf, vid):
        self._ausfuehren(lambda: self.vorschlaege.wiederherstellen(vid), lambda _r: _("Proposal restored."))

    def zurueckholen(self, _knopf, vid):
        self._ausfuehren(lambda: self.vorschlaege.zurueckholen(self.dbstate.db, vid),
                         lambda _r: _("Reverted. The previous state is back in the family tree."))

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
        # Test ohne Klick: mit MOBILEACCESS_AUTOSTART=1 nach dem Öffnen eines Baums einschalten
        self.baum_pruefen()
        if os.environ.get("MOBILEACCESS_AUTOSTART") and self.dbstate.db.is_open():
            self.knopf.set_active(True)

    # ── Anfrage im Hauptthread ──────────────────────────────────────────
    def im_hauptthread(self, methode, pfad, kopf, rumpf):
        fertig = threading.Event()
        ergebnis = {}
        # Entweder beginnt die Anfrage im Hauptthread oder sie wird nach Ablauf der Wartezeit verworfen, nie beides:
        # sonst bekäme gwAnd einen Fehler gemeldet und der Vorschlag würde später trotzdem gespeichert.
        schloss = threading.Lock()
        stand = {"begonnen": False, "verworfen": False}

        def ausfuehren():
            with schloss:
                if stand["verworfen"]:
                    return False
                stand["begonnen"] = True
            try:
                if not self.dbstate.db.is_open():
                    raise Fehler(503, _("No family tree open."))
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
            with schloss:
                stand["verworfen"] = not stand["begonnen"]
            if stand["verworfen"]:
                return 504, {"error": {"code": 504, "message": _("Gramps does not respond")}}, {}
            fertig.wait()  # läuft schon im Hauptthread: das echte Ergebnis abwarten
        return ergebnis["r"]
