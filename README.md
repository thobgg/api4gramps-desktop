# api4gramps-desktop

Erweiterung (Gramplet) für [Gramps Desktop](https://gramps-project.org/) 6.0. Sie beantwortet einen Teil der
Gramps Web API direkt aus dem laufenden Gramps Desktop. So kann die Android-App
[gwAnd](https://github.com/thobgg/gwAnd) einen Stammbaum zeigen, der nur in Gramps Desktop gepflegt wird, ohne
Gramps-Web-Server.

Kein offizielles Projekt von Gramps oder Gramps Web.

**Stand: Prototyp.** Getestet unter Linux mit Gramps 6.0.6 und gwAnd 1.4.1. Unter Windows noch nicht ausprobiert.

## So funktioniert es

- Im Gramplet „Für gwAnd freigeben“ einschalten. Gramps zeigt Adresse und einen Zugangscode, der in gwAnd als
  Passwort dient.
- gwAnd liest Personen, Lebenslauf, Familie und Jahrestage aus dem geöffneten Stammbaum.
- Schreiben geht nur als Vorschlag: Ein neues Ereignis aus gwAnd erscheint im Gramplet in einer Liste.
  Erst „Übernehmen“ schreibt es in den Stammbaum, in einem Schritt, den Bearbeiten › Rückgängig zurücknimmt.
  Das Ereignis wird nach Datum einsortiert.
- Andere Änderungen (löschen, Namen ändern, Personen anlegen) lehnt die Erweiterung mit Begründung ab.

Gramps Desktop bleibt das einzige Programm, das den Stammbaum öffnet. Alle Zugriffe laufen über die Verbindung,
die Gramps ohnehin offen hat.

## Grenzen

- Der Dienst lauscht nur auf 127.0.0.1. Ein Handy erreicht ihn bisher nur über USB (`adb reverse tcp:5059 tcp:5059`).
- Nach einem Neustart von Gramps muss man sich in gwAnd neu anmelden.
- Fotos, Suche, Orts- und Quellenseiten fehlen noch.
- Das Gramplet ist bisher nur deutsch.

## Einrichten zum Ausprobieren

Den Ordner `GwandDienst` nach `~/.gramps/gramps60/plugins/` kopieren (kein Symlink, Gramps folgt ihnen beim Suchen
nicht), Gramps neu starten und auf der Übersicht das Gramplet „gwAnd-Dienst“ hinzufügen.

## Lizenz

GPL-2.0-or-later, siehe [LICENSE](LICENSE). Die Erweiterung enthält keinen Code aus gramps-web-api.
