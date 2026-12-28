# api4gramps-desktop

[English](README.md) | Deutsch

**Mobile Access** ist eine Erweiterung (Gramplet) für [Gramps Desktop](https://gramps-project.org/) 6.0. Sie
beantwortet einen Teil der Gramps Web API direkt aus dem laufenden Gramps Desktop. So kann die Android-App
[gwAnd](https://github.com/thobgg/gwAnd) einen Stammbaum zeigen, der nur in Gramps Desktop gepflegt wird, ohne
Gramps-Web-Server.

Kein offizielles Projekt von Gramps oder Gramps Web.

**Stand: Vorschau.** Getestet unter Linux mit Gramps 6.0.6. Unter Windows noch nicht ausprobiert. Verbinden per
QR-Code braucht gwAnd ab Version 1.5 (noch nicht erschienen); mit älteren Versionen geht die Anmeldung von Hand.

## So funktioniert es

- Stammbaum öffnen, dann das Gramplet „Mobile Access“ einschalten.
- Gramps zeigt einen QR-Code. Mit der Handykamera oder dem Knopf „QR-Code von Gramps Desktop scannen“ in gwAnd scannen und die
  Rückfrage bestätigen. Von Hand geht es mit der angezeigten Adresse, dem Benutzernamen `gwand` und dem Code als
  Passwort. Der Code gilt für eine Anmeldung, danach zeigt Gramps einen neuen.
- gwAnd liest Personen, Lebenslauf, Familie und Jahrestage aus dem geöffneten Stammbaum.
- Schreiben geht nur als Vorschlag: Eine Änderung aus gwAnd erscheint im Gramplet in einer Liste, mit altem und
  neuem Wert. Erst „Übernehmen“ schreibt sie in den Stammbaum, in einem Schritt, den Bearbeiten › Rückgängig
  zurücknimmt.
- Bisher möglich: Änderungen an einer Person und an Ereignissen, die nur sie betreffen. Das sind Name und
  Geschlecht, Ereignisse anlegen, ändern und verschieben sowie das Alter bei einem Ereignis. Ein neues Ereignis wird
  nach Datum einsortiert.
- Andere Änderungen (Familien, mit anderen geteilte Ereignisse, löschen, neue Personen, Orte, Quellen, Fotos) lehnt
  die Erweiterung mit Begründung ab.

Gramps Desktop bleibt das einzige Programm, das den Stammbaum öffnet. Alle Zugriffe laufen über die Verbindung,
die Gramps ohnehin offen hat.

## Datensicherheit

- Ein Vorschlag speichert nur die Felder, die gwAnd geändert hat, mit altem und neuem Wert. Felder, die gwAnd nicht
  angefasst hat, bleiben in Gramps, wie sie sind.
- „Übernehmen“ schreibt nur, wenn die geänderten Felder in Gramps noch den alten Wert haben. Hat sie inzwischen
  jemand geändert, zeigt der Vorschlag den Konflikt und lässt sich nicht übernehmen; es wird nichts überschrieben.
  Ein neues Ereignis verträgt sich immer mit anderen Änderungen.
- gwAnd muss vom aktuellen Stand ausgehen: Eine Änderung auf Grundlage einer veralteten Kopie wird abgelehnt, gwAnd
  bittet dann, neu zu laden.
- Vorschläge und ein Protokoll liegen je Stammbaum im Datenordner von Gramps (`mobileaccess/<Baum-ID>`), so
  geschrieben, dass ein Absturz oder Stromausfall keine halbe Datei hinterlässt. gwAnd bekommt erst danach seine
  Bestätigung.
- Nichts wird gelöscht. „Verwerfen“ legt einen Vorschlag in den Verlauf, dort lässt er sich wiederherstellen.
  „Übernehmen“ protokolliert den Stand vorher und nachher; „Zurückholen“ im Verlauf stellt den vorigen Stand auch
  nach einem Neustart von Gramps wieder her, sofern die Datensätze seitdem nicht geändert wurden.

## Sicherheit

- Eingeschaltet ist der Dienst im Heimnetz erreichbar. Ohne den Code aus dem Gramplet kommt niemand hinein, und
  jeder Code gilt nur für eine Anmeldung.
- Die Verbindung ist unverschlüsselt (HTTP). Nur im eigenen, vertrauenswürdigen Netz nutzen, nicht in öffentlichen
  WLANs.
- Eine Firewall auf dem Rechner muss den gewählten TCP-Port (Vorgabe 5059) aus dem Heimnetz zulassen.

## Grenzen

- Nach einem Neustart von Gramps muss man gwAnd neu verbinden.
- Fotos, Suche, Orts- und Quellenseiten fehlen noch.
- Das Gramplet gibt es auf Englisch und Deutsch.

## Einrichten zum Ausprobieren

Benötigt Gramps 6.0 und gwAnd ab 1.5.

1. `MobileAccess-<Version>.zip` unter [Releases](https://github.com/thobgg/api4gramps-desktop/releases) laden und in
   den Plugin-Ordner von Gramps entpacken, sodass dort der Ordner `MobileAccess` liegt:
   - Windows: `%APPDATA%\gramps\gramps60\plugins`
   - Linux: `~/.gramps/gramps60/plugins` (kein Symlink, Gramps folgt ihnen beim Suchen nicht)
2. Gramps neu starten, einen Stammbaum öffnen und auf der Übersicht das Gramplet „Mobile Access“ hinzufügen.

## Lizenz

GPL-2.0-or-later, siehe [LICENSE](LICENSE). Die Erweiterung enthält keinen Code aus gramps-web-api.

Für den QR-Code liegt python-qrcode 8.2 bei (BSD-3-Clause, siehe
[MobileAccess/mitgeliefert/qrcode/LICENSE](MobileAccess/mitgeliefert/qrcode/LICENSE)), weil Gramps für Windows es nicht
mitbringt. Ein installiertes Paket qrcode hat Vorrang.
