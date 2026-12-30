# Lizenz- und Quellenhinweise

Der Quellcode, die Tests, die Dokumentation, die Paketdateien und das eigene App-Symbol in `packaging/event-viewer.svg` stehen unter der [MIT-Lizenz](LICENSE). Copyright © 2026 ReMaker9. Teile des Projekts wurden mit generativer KI erstellt.

Im DEB befindet sich der MIT-Text in `/usr/share/doc/event-viewer/copyright`. Das Paket enthält keine fremden Symbolthemen, Schriftdateien, Bibliotheken oder Systemprogramme.

Im Flatpak liegt die MIT-Lizenz in `/app/share/doc/event-viewer/LICENSE`. Die separat installierte [GNOME-Laufzeit](https://gitlab.gnome.org/GNOME/gnome-build-meta) liefert Python, die GTK-Komponenten, die Symbole des Laufzeitsystems und [libsystemd](https://github.com/systemd/systemd) zum Lesen des Journals (LGPL-2.1-or-later). Die Flatpak-Datei enthält nur die Anwendung mit ihren Metadaten, ihrem eigenen Symbol und der Dokumentation.

## Anzeige auf dem Desktop

Event Viewer lädt die Symbole auf dem Rechner aus dem installierten GTK-Symbolthema. Die Bildschirmaufnahmen `ereignisanzeige.png`, `kontextmenue.png` und `mcp.png` im Repository zeigen die Anwendung mit Beispieldaten. Die folgenden Bildbestandteile sind von der Projektlizenz ausgenommen. GTK hat die Symbole für die Anzeige skaliert und symbolische Grafiken teilweise eingefärbt.

| Bestandteil | Quelle und Urheber | Lizenz |
| --- | --- | --- |
| Programm- und Systemsymbole aus Mint-Y 1.9.9 | © 2015 Sam Hewitt und Alexey Varfolomeev · [Mint-Y, Paketvermerk für usr/share/icons](https://github.com/linuxmint/mint-y-icons/blob/master/debian/copyright) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| Linux-Mint-Logo aus mint-artwork 2.0.1 | © 2012–2018 Linux Mint · [mint-artwork](https://github.com/linuxmint/mint-artwork) · Systemdatei `/usr/share/icons/hicolor/scalable/apps/linuxmint-logo.svg` | [GPL-3.0-or-later](https://www.gnu.org/licenses/gpl-3.0.html) laut Paketvermerk |
| Weitere symbolische Icons aus Adwaita 50.0 | © 2002–2014 GNOME Project · [Adwaita](https://github.com/GNOME/adwaita-icon-theme/tree/50.0) | [CC BY-SA 3.0 US](https://creativecommons.org/licenses/by-sa/3.0/us/) oder LGPLv3. Für einzelne Symbole wie pan-down-symbolic nennt der Paketvermerk [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) und Jakub Steiner als möglichen Urheber. |

Die Namen und Zeichen der Programme und Distributionen dienen der Zuordnung der Protokollquellen. Das Projekt ist unabhängig. Es werden keine Markenrechte eingeräumt.

Die Menüaktionen der DEB-Version starten lokal installierte Programme. Dazu gehören `tail` aus GNU Coreutils (GPL-3.0-or-later), `journalctl` und das bevorzugte Terminal sowie der Standard-Dateimanager. Das DEB enthält keine Kopien dieser Programme.

## MCP

Die Implementierung in `mcp_server.py` verwendet die Python-Standardbibliothek und das vorhandene Lesemodul. Sie orientiert sich am [MCP-Protokoll](https://modelcontextprotocol.io/specification/2025-11-25/server/tools). Das Paket enthält weder ein fremdes MCP-SDK noch einen MCP-Client.

## Systemkomponenten

Diese Komponenten werden vom Betriebssystem bereitgestellt. Die vollständigen Lizenztexte und Ausnahmen der installierten Versionen stehen unter `/usr/share/doc/<Paket>/copyright`.

| Verwendung | Pakete und Lizenzhinweise |
| --- | --- |
| Interpreter und Standardbibliothek | [Python 3](https://docs.python.org/3/license.html), PSF License Version 2 und weitere Hinweise · python3 |
| Fenster, Dateiauswahl, Zwischenablage | [GTK 4](https://gitlab.gnome.org/GNOME/gtk), [GLib und GIO](https://gitlab.gnome.org/GNOME/glib), GNU LGPL · libgtk-4-1, gir1.2-gtk-4.0, libglib2.0-0 bzw. libglib2.0-0t64 |
| GTK-Anbindung | [PyGObject](https://pygobject.gnome.org/), LGPL-2.1-or-later · python3-gi, python3-gi-cairo |
| Zeitverlauf und Zeichnungen | [Cairo](https://www.cairographics.org/), [Pycairo](https://pycairo.readthedocs.io/), LGPL-2.1 oder MPL-1.1 · libcairo2, python3-cairo |
| Lesen des Journals über journalctl | [systemd](https://github.com/systemd/systemd), überwiegend LGPL-2.1-or-later · systemd |
