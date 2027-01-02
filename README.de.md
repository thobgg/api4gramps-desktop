# api4gramps-desktop

[English](README.md) | Deutsch

**Mobile Access** ist eine Erweiterung (Gramplet) für [Gramps Desktop](https://gramps-project.org/) 6.0. Sie
beantwortet einen Teil der Gramps Web API direkt aus dem laufenden Gramps Desktop. So kann die Android-App
[gwAnd](https://github.com/thobgg/gwAnd) einen Stammbaum zeigen, der nur in Gramps Desktop gepflegt wird, ohne
Gramps-Web-Server.

Kein offizielles Projekt von Gramps oder Gramps Web.

<img src="docs/bilder/gramplet-de.webp" width="70%" alt="Das Gramplet Mobile Access in Gramps Desktop: QR-Code, gekoppelte Handys und zwei Vorschläge">

<img src="docs/bilder/tab-baum.webp" width="49%" alt="gwAnd am Tablet: Baum mit Fotos, aus Gramps Desktop">
<img src="docs/bilder/tab-vorschlag.webp" width="49%" alt="gwAnd am Tablet: eine Änderung geht als Vorschlag an Gramps Desktop">

Die Bilder zeigen den erfundenen Demo-Baum „Falkenrath“ (CC0) auf einem Tablet.

gwAnd läuft auf Android-Handys und -Tablets; wo hier „Handy“ steht, geht ein Tablet genauso.

## In fünf Schritten

1. **gwAnd aufs Handy:** die Datei `gwAnd-<Version>.apk` von der
   [gwAnd-Seite](https://github.com/thobgg/gwAnd/releases/latest) laden und installieren.
2. **Mobile Access in Gramps:** wie unter [Einrichten](#einrichten-zum-ausprobieren) beschrieben installieren, dann
   Gramps neu starten.
3. **Gramplet einblenden:** Stammbaum öffnen, links „Übersicht“ wählen, mit der rechten Maustaste auf die freie
   Fläche klicken, „Ein Gramplet hinzufügen“ › „Mobile Access“.
4. **Einschalten:** den Schalter „Für gwAnd freigeben“ umlegen. Fragt die Firewall des Rechners nach, den Zugriff im
   eigenen (privaten) Netz erlauben.
5. **Koppeln:** Das Handy ist im selben WLAN. Den QR-Code im Gramplet mit der Handykamera scannen und in gwAnd
   bestätigen. Der Stammbaum erscheint. Ein kurzes Video zeigt das Koppeln (englisch): <https://youtu.be/SGdOvI5Fg6I>

Geht es später einmal nicht mehr: Läuft Gramps, ist der Stammbaum offen und der Schalter an? Ist das Handy im WLAN
zu Hause, und zwar im normalen, nicht im Gast-WLAN? Wenn ja, den QR-Code neu scannen; der Rechner hat dann vermutlich eine neue Adresse im Netz bekommen.

**Stand: Vorschau.** Version 0.9.0 getestet unter Linux mit Gramps 6.0.6 und einem Handy, Version 0.1.0 auch unter
Windows mit Gramps 6.0.8. Verbinden per QR-Code braucht gwAnd ab Version 1.5. Empfohlen ist gwAnd ab 1.5.2: Ältere
Fassungen zeigen nach dem Trennen eines Handys einen Fehler statt der Anmeldung. Vorschläge für Familien brauchen
gwAnd ab 1.6.1, das auch anzeigt, was in Gramps Desktop noch wartet. Orte, Quellen und Archive brauchen gwAnd ab
1.6.2 und Mobile Access ab 0.5.1, die Verwandtschaft zwischen zwei Personen gwAnd ab 1.6.3 und Mobile Access ab
0.5.2, der Blog gwAnd ab 1.7 und Mobile Access ab 0.5.3, Lesezeichen und der Export gwAnd ab 1.6.3 und Mobile Access
ab 0.5.4, die Suche und die Listen der Ereignisse, Familien und Notizen gwAnd ab 1.8 und Mobile Access ab 0.6.0,
das Beziehungsdiagramm und die Liste „Schau dir das an“ gwAnd ab 1.9 und Mobile Access ab 0.7.0, Fotos gwAnd ab 1.9.1
und Mobile Access ab 0.8.0, die Zeitleiste über den ganzen Stammbaum und die Karte gwAnd ab 1.10 und Mobile Access
ab 0.9.0. All das wurde in Gramps selbst mit einem Tablet getestet, die Liste „Schau dir das an“
mit einer Person darauf.

## So funktioniert es

- Stammbaum öffnen, dann das Gramplet „Mobile Access“ einschalten.
- Gramps zeigt einen QR-Code. Mit der Handykamera oder dem Knopf „QR-Code von Gramps Desktop scannen“ in gwAnd scannen und die
  Rückfrage bestätigen. Von Hand geht es mit der angezeigten Adresse, dem Benutzernamen `gwand` und dem Code als
  Passwort. Der Code gilt für eine Anmeldung, danach zeigt Gramps einen neuen.
- Hat der Rechner mehrere Netze (Kabel und WLAN, Tethering), bietet das Gramplet die Auswahl „Adresse für das
  Handy“; der QR-Code folgt ihr.
- Ein kurzes Video zeigt das Koppeln Schritt für Schritt (englisch): <https://youtu.be/SGdOvI5Fg6I>
- Ein gekoppeltes Handy bleibt angemeldet, auch nach einem Neustart von Gramps. Das Gramplet führt es unter
  „Gekoppelte Handys“; „Trennen“ beendet seine Anmeldung sofort. Ein Handy, das 90 Tage nicht benutzt wurde, wird
  von selbst getrennt. Wird ein Handy erneut gekoppelt, ersetzt es seinen früheren Eintrag (gwAnd ab 1.6.2; davor
  kommt mit jedem Koppeln ein Eintrag hinzu).
- gwAnd zeigt den geöffneten Stammbaum wie bei Gramps Web: Baum und Fächer, Personenliste mit Namenssuche, Profile
  mit Lebenslauf und Familie, Fotos und Jahrestage.
- Schreiben geht nur als Vorschlag: Eine Änderung aus gwAnd erscheint im Gramplet in einer Liste, mit altem und
  neuem Wert. Erst „Übernehmen“ schreibt sie in den Stammbaum, in einem Schritt, den Bearbeiten › Rückgängig
  zurücknimmt.
- Möglich an einer Person: Name und Geschlecht, Ereignisse anlegen, ändern und verschieben, die nur sie betreffen,
  sowie das Alter bei einem Ereignis. Ein neues Ereignis wird nach Datum einsortiert und kann einen neuen Ort
  mitbringen (nur der Name).
- Möglich an Familien: eine neue Person, allein oder als Partner, Vater, Mutter oder Kind; eine vorhandene Person
  als Verwandter; ein Kind oder einen Elternteil aus einer Familie lösen; Kinder umordnen; ein neues
  Familienereignis. Eine neue Person und die Familie, zu der sie gehört, kommen als ein Vorschlag an.
- gwAnd kann abfragen, welche Vorschläge noch warten, und sie bis zum Übernehmen anzeigen.
- Andere Änderungen (zwischen Personen geteilte Ereignisse, ein Familienereignis ändern, einen Elternteil in einem
  Schritt ersetzen, löschen, zusammenführen, Quellen, Zitate) lehnt die Erweiterung mit Begründung ab.

Gramps Desktop bleibt das einzige Programm, das den Stammbaum öffnet. Alle Zugriffe laufen über die Verbindung,
die Gramps ohnehin offen hat.

## Datensicherheit

- Ein Vorschlag speichert nur die Felder, die gwAnd geändert hat, mit altem und neuem Wert. Felder, die gwAnd nicht
  angefasst hat, bleiben in Gramps, wie sie sind.
- „Übernehmen“ schreibt nur, wenn die geänderten Felder in Gramps noch den alten Wert haben. Hat sie inzwischen
  jemand geändert, zeigt der Vorschlag den Konflikt und lässt sich nicht übernehmen; es wird nichts überschrieben.
  Ein neues Ereignis verträgt sich immer mit anderen Änderungen.
- Ein Vorschlag für eine Familie wird in einem Schritt übernommen, zusammen mit den Verweisen in den beteiligten
  Personen (Familie eines Elternteils, Elternfamilie eines Kindes), so wie Gramps selbst sie führt. Übernommen wird
  nur, wenn der Platz eines Elternteils noch frei und die Kinderliste bis auf den Vorschlag unverändert ist. Solange
  in Gramps ein Bearbeitungsfenster der Familie oder einer beteiligten Person offen ist, warten „Übernehmen“ und
  „Zurückholen“.
- gwAnd muss vom aktuellen Stand ausgehen: Eine Änderung auf Grundlage einer veralteten Kopie wird abgelehnt, gwAnd
  bittet dann, neu zu laden.
- Scheitert gwAnd mitten in einer Änderung aus zwei Schritten, nimmt es das schon Gesendete zurück; der Verlauf
  zeigt das als „von gwAnd zurückgenommen“. Was im Stammbaum steht, kann gwAnd nicht löschen.
- Vorschläge und ein Protokoll liegen je Stammbaum im Datenordner von Gramps (`mobileaccess/<Baum-ID>`), so
  geschrieben, dass ein Absturz oder Stromausfall keine halbe Datei hinterlässt. gwAnd bekommt erst danach seine
  Bestätigung.
- Nichts wird gelöscht. „Verwerfen“ legt einen Vorschlag in den Verlauf, dort lässt er sich wiederherstellen.
  „Übernehmen“ protokolliert den Stand vorher und nachher; „Zurückholen“ im Verlauf stellt den vorigen Stand auch
  nach einem Neustart von Gramps wieder her, sofern die Datensätze seitdem nicht geändert wurden.

## Sicherheit

- Eingeschaltet ist der Dienst in jedem Netz erreichbar, mit dem der Rechner verbunden ist. Ohne den Code aus dem
  Gramplet kommt niemand hinein, und jeder Code gilt nur für eine Anmeldung. Ohne Anmeldung nennt der Dienst nicht
  einmal den Namen des Stammbaums.
- Ein gekoppeltes Handy sieht den ganzen Stammbaum, auch Datensätze, die in Gramps als privat markiert sind, und
  kann ihn vollständig als Datei holen (Export).
- Kein Anmelde-Token liegt im Klartext auf der Platte. Das Gramplet speichert von jedem Handy nur einen Fingerabdruck
  (SHA-256) des Erneuerungs-Tokens, im selben Ordner wie die Vorschläge. Das Zugangs-Token gilt 15 Minuten und liegt
  nur im Speicher, wie bei Gramps Web.
- Die Verbindung ist unverschlüsselt (HTTP). Nur im eigenen, vertrauenswürdigen Netz nutzen, nicht in öffentlichen
  WLANs.
- Eine Firewall auf dem Rechner muss den gewählten TCP-Port (Vorgabe 5059) aus dem Netz zulassen, in dem das Handy
  ist.

## Von unterwegs

Mobile Access verschlüsselt die Verbindung nicht und ist für das eigene Netz gedacht. Von unterwegs geht es trotzdem
sicher, wenn das Handy über ein VPN mit dem Heimnetz verbunden ist. Dann verhält es sich wie im WLAN daheim: gleiche
Adresse, gleiche Kopplung, nichts neu einzurichten.

Mit einer FRITZ!Box:

1. In der FRITZ!Box unter „Internet › Freigaben › VPN (WireGuard)“ eine Verbindung für ein einzelnes Gerät anlegen.
   Die Anleitung des Herstellers: <https://fritz.com/service/vpn/>
2. Auf dem Handy die App „WireGuard“ installieren und den QR-Code der FRITZ!Box scannen.
3. Unterwegs WireGuard einschalten, dann gwAnd wie gewohnt öffnen.

Zu beachten:

- Gramps muss am Rechner laufen und die Freigabe eingeschaltet sein; der Rechner darf nicht im Ruhezustand sein.
- Das Handy muss daheim schon einmal gekoppelt worden sein.
- In einem fremden WLAN mit demselben Adressbereich wie daheim (bei FRITZ!Boxen ab Werk 192.168.178.x) kommt die
  Verbindung nicht zustande. Über Mobilfunk gibt es das Problem nicht.
- Andere Router und VPN-Dienste gehen ebenso, solange das Handy den Rechner darüber unter seiner Heimadresse erreicht.

Getestet mit einem Handy im Mobilfunk und dem WireGuard-VPN einer FRITZ!Box.

## Grenzen

- Orte, Quellen, Archive, Zitate und Notizen lassen sich lesen, aber nicht ändern. gwAnd zeigt sie ab Version 1.6.2;
  gwAnd bis 1.6.1 fragt sie bei Gramps Desktop nicht ab und zeigt im Reiter „Mehr“ stattdessen einen Hinweis. Der
  Verwandtschaft zur Startperson und zwischen zwei Personen zeigt gwAnd ab 1.6.3. Der Blog funktioniert wie bei
  Gramps Web: Ein Beitrag ist eine Quelle mit dem Tag „Blog“ (Titel, Autor, die erste Notiz als Text, die Bilder
  ihrer Galerie, ein Attribut „Date“ als JJJJ-MM-TT); gwAnd zeigt die Beiträge ab Version 1.7. Änderungsverlauf,
  Berichte und DNA-Treffer stehen nicht zur Verfügung; gwAnd ab 1.6.3 blendet sie bei Gramps Desktop aus.
- Lesezeichen sind die eine Änderung, die ohne Vorschlag gespeichert wird: Eine in gwAnd gemerkte Person wird ein
  Lesezeichen von Gramps Desktop (Menü „Lesezeichen“); Gramps sichert es, wenn es den Stammbaum schließt. Personen,
  die vor Mobile Access 0.5.4 nur auf dem Handy gemerkt waren, werden nicht übernommen.
- Der Export liefert den ganzen Stammbaum als Gramps XML, GEDCOM 5.5.1 oder CSV, geschrieben von den Exportern von
  Gramps Desktop. Solange reagiert Gramps nicht. GEDCOM 7 gibt es nicht (Gramps 6.0 hat dafür keinen Exporter);
  gwAnd bis 1.7 bietet es noch an und zeigt dann einen Fehler.
- Die Suche findet ganze Wörter in Namen, Beschreibungen, Notizen, Titeln und Gramps-IDs, ohne Rücksicht auf
  Groß- und Kleinschreibung und Akzente; gwAnd hängt an das letzte Wort das Zeichen für „beginnt mit“. Sie findet
  dieselben Einträge wie Gramps Web, zeigt sie aber unter Umständen in anderer Reihenfolge. Datumsangaben und
  Notizarten werden nicht durchsucht. Der Index liegt nur im Speicher, entsteht bei der ersten Suche und neu, nachdem
  sich der Stammbaum geändert hat (deutlich unter einer Sekunde bei einem Baum mit 500 Personen; mit großen Bäumen
  nicht gemessen).
- Die Listen der Ereignisse, Familien und Notizen werden mit den Filterregeln von Gramps Desktop gefiltert. Wo
  Gramps Web die Zeit zwischen zwei Daten selbst ausschreibt, verwendet Mobile Access die Schreibweise von Gramps
  („um 0 Tage“, „1 Tag“).
- Das Beziehungsdiagramm zeigt die Personen bis zu einer gewählten Zahl von Schritten um eine Person und die Kette
  zwischen zwei Blutsverwandten. Eine Kette, die über eine Ehe läuft (etwa zum Schwager), wird nicht gefunden;
  Gramps Web findet sie ab API 3.27.
- Die Liste „Schau dir das an“ wird im Gramplet gefüllt: „In Gramps Gewähltes hinzufügen“ bietet an, was in Gramps
  gerade gewählt ist – Person, Familie, Ereignis, Ort, Quelle, Zitat, Archiv, Notiz oder Medium. Sie fasst bis zu
  50 Einträge, wird je Stammbaum gespeichert und ändert nichts am Stammbaum. gwAnd zeigt sie beim Start und beim
  Neuladen; das Handy wird nicht benachrichtigt.
- Die Zeitleiste über den ganzen Stammbaum und die Karte aller Orte zeigt gwAnd ab 1.10, beide mit Filter nach
  einer Person, ihren Vorfahren oder Nachkommen. Ein Ort erscheint nur auf der Karte, wenn er in Gramps Breite und
  Länge hat. Für beide schickt Mobile Access alle Ereignisse des Stammbaums in einer Antwort (unter einer Sekunde
  bei 2500 Ereignissen; mit großen Bäumen nicht gemessen).
- Ein Foto aus gwAnd (Kamera oder Galerie, für eine Person) kommt als Vorschlag mit kleiner Vorschau an. gwAnd
  verkleinert es vorher (längste Kante 2560 Pixel, höchstens 4 MB) und speichert es neu; dabei gehen der Aufnahmeort
  und andere Angaben in der Datei verloren. „Übernehmen“ kopiert es in den Ordner `gwAnd` im Medienordner des
  Stammbaums (ohne Medienordner nimmt Gramps Ihren Bilderordner) und hängt es an die Person. Rückgängig entfernt den
  Eintrag aus dem Stammbaum; die Datei bleibt im Medienordner. Höchstens 20 Fotos können warten; von verworfenen
  bleiben die neuesten 20 für „Wiederherstellen“ erhalten. Fotos an Ereignissen oder Quellen, das Hauptbild
  nachträglich ändern, Gesichtsausschnitte und Texterkennung gibt es nicht.
- Bis ein Vorschlag übernommen ist, zeigt gwAnd den vorigen Stand, und eine neue Person lässt sich noch nicht öffnen
  oder weiter bearbeiten.
- Handy und Rechner müssen sich gegenseitig erreichen. Gastnetze und viele öffentliche Netze trennen Geräte
  voneinander. USB- und Bluetooth-Tethering des Handys gehen ebenfalls (mit einem Handy getestet): im Gramplet die
  Adresse dieses Netzes wählen und den Port in der Firewall dafür freigeben.
- Die Zeilen eines Vorschlags sind in der Sprache von Gramps Desktop, auch wenn gwAnd sie anzeigt.
- Das Gramplet gibt es auf Englisch und Deutsch.

## Einrichten zum Ausprobieren

Benötigt Gramps 6.0 und gwAnd ab 1.5.

1. `MobileAccess-<Version>.zip` unter [Releases](https://github.com/thobgg/api4gramps-desktop/releases) laden und in
   den Plugin-Ordner von Gramps entpacken, sodass dort der Ordner `MobileAccess` liegt:
   - Windows: `%APPDATA%\gramps\gramps60\plugins`
   - Linux: `~/.local/share/gramps/gramps60/plugins` (kein Symlink, Gramps folgt ihnen beim Suchen nicht)
2. Gramps neu starten, einen Stammbaum öffnen und auf der Übersicht das Gramplet „Mobile Access“ hinzufügen.

Oder mit dem Addon-Manager von Gramps: dort im Reiter „Projekte“ ein Projekt mit der Adresse
`https://raw.githubusercontent.com/thobgg/api4gramps-desktop/addons/gramps60` hinzufügen, dann „Mobile Access“ aus
der Liste installieren. (Getestet mit den Funktionen von Gramps hinter dem Addon-Manager, noch nicht durch Klicken
in seinem Fenster.)

## Lizenz

GPL-2.0-or-later, siehe [LICENSE](LICENSE). Die Erweiterung enthält keinen Code aus gramps-web-api.

Für den QR-Code liegt python-qrcode 8.2 bei (BSD-3-Clause, siehe
[MobileAccess/mitgeliefert/qrcode/LICENSE](MobileAccess/mitgeliefert/qrcode/LICENSE)), weil Gramps für Windows es nicht
mitbringt. Ein installiertes Paket qrcode hat Vorrang.
