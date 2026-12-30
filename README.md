# Event Viewer · Ereignisanzeige für Linux Mint

System- und Anwendungsprotokolle in einem Fenster durchsuchen, nach Fehlern filtern und die Originalmeldung lesen. Die deutschsprachige GTK-4-Oberfläche orientiert sich an der Windows-Ereignisanzeige. Die Anwendung arbeitet lokal mit den Rechten des angemeldeten Benutzers.

![Ereignisanzeige mit Navigationsbaum, Zeitverlauf und ausgewählter WLAN-Meldung](ereignisanzeige.png)

Die Aufnahme zeigt die Anwendung mit künstlichen Beispieldaten. Im normalen Betrieb erscheinen ausschließlich Einträge aus lesbaren Quellen.

## Installation

Lade das gewünschte Paket aus den [GitHub-Releases](https://github.com/ReMaker9/event-viewer/releases/latest) herunter. Beide Varianten können gleichzeitig installiert sein. Sie haben getrennte Menüeinträge und MCP-Einstellungen. Starte die Anwendung mit deinem normalen Benutzerkonto.

### Flatpak für x86_64

Öffne die Datei in der Anwendungsverwaltung oder führe im Download-Ordner diese Befehle aus.

```sh
flatpak install --user --bundle ./event-viewer_1.3.0_x86_64.flatpak
flatpak run io.github.ReMaker9.EventViewer
```

Der Menüeintrag heißt **Ereignisanzeige (Flatpak)**. Das Paket benötigt die GNOME-Laufzeit 51 und verweist dafür auf Flathub. Die Anwendung selbst wird als [einzelne Flatpak-Datei](https://docs.flatpak.org/en/latest/single-file-bundles.html) auf GitHub verteilt. Für ein Update lade die neue Datei von dort herunter. Mit `flatpak uninstall --user io.github.ReMaker9.EventViewer` entfernst du die Anwendung.

Das Flatpak liest das Journal über [libsystemd](https://www.freedesktop.org/software/systemd/man/latest/sd_journal_open.html). Die [Dateifreigaben](https://docs.flatpak.org/en/latest/sandbox-permissions.html) sind auf die Journalverzeichnisse `/var/log/journal` und `/run/log/journal` sowie die unten genannten automatischen Protokollquellen beschränkt und nur lesbar. Für weitere Dateien und den CSV-Export nutzt du den Dateidialog. Dabei kann in den Details ein Portalpfad unter `/run/user/…/doc/` erscheinen. Das Paket fordert weder Netzwerkzugriff noch eine Berechtigung zum Start beliebiger Host-Befehle an.

### DEB für Linux Mint

Öffne das DEB-Paket in der Paketverwaltung oder führe im Download-Ordner diese Befehle aus.

```sh
sudo apt install ./event-viewer_1.3.0-1_all.deb
event-viewer
```

Der Menüeintrag heißt **Ereignisanzeige**. Zum Entfernen genügt `sudo apt remove event-viewer`.

## Bedienung

- Wähle links eine Quelle. Die Pfeile öffnen und schließen die Bereiche **Systemprotokolle** und **Anwendungen**.
- Die Suche berücksichtigt Meldung, Quelle, Computer, Prozess-ID und Protokoll. Wähle eine Stunde, 24 Stunden, sieben oder 30 Tage oder den gesamten verfügbaren Zeitraum.
- Ein Klick auf eine Stufe in der Legende setzt oder entfernt den Filter. Der Zeitverlauf zählt die gefilterten Einträge in 144 gleich langen Abschnitten. Zeige mit der Maus auf einen Abschnitt, um die Anzahlen zu lesen.
- Sortiere die Liste über die Spaltenköpfe. Wähle eine Zeile und wechsle zwischen **Allgemein** und **Rohdaten**. Die Trennlinie über den Details ist verschiebbar.
- **Live** fragt alle vier Sekunden nach Änderungen. Schalte es für eine ruhige Ansicht aus. Mit F5 lädst du die Daten manuell neu.
- Über **Protokolldatei öffnen** oder `event-viewer /pfad/zur/datei.log` öffnest du eine einzelne lokale Datei. Mit einem Klick auf einen Eintrag im Baum kehrst du zu den lokalen Quellen zurück.
- **Exportieren** speichert alle aktuell gefilterten Zeilen in der gewählten Sortierung als UTF-8-CSV mit Semikolon. Formelähnliche Felder erhalten ein vorangestelltes Apostroph. Die Rohdaten bleiben außerhalb der CSV. Prüfe Protokollinhalte vor der Weitergabe auf vertrauliche Daten.

| Tastenkürzel | Aktion |
| --- | --- |
| Strg+F | Suche fokussieren |
| Strg+O | Datei öffnen |
| Strg+S | CSV exportieren |
| Strg+Umschalt+C | Angezeigte Details kopieren |
| F5 | Aktualisieren |

## Protokolldatei und Kontextmenü

Unter den Details steht der vollständige Pfad der **Protokolldatei**. Bei einem langen Pfad zeigt ein Mauszeiger über dem Feld den ganzen Namen. Das Kopiersymbol übernimmt ihn ungekürzt. Auch die allgemeinen Details, der CSV-Export und das MCP-Werkzeug `get_event_details` enthalten den Pfad, soweit er ermittelt werden konnte.

![Kontextmenü einer ausgewählten Meldung mit Terminal, Dateimanager und Kopierfunktion](kontextmenue.png)

Ein Rechtsklick in der Liste wählt die betreffende Zeile aus.

- **Live-Ausgabe** im Flatpak zeigt die letzten 200 Einträge der Datei oder der gewählten Journalquelle in einem eigenen Fenster. Bei lokalen Journalquellen durchsucht sie die letzten 24 Stunden. Sie aktualisiert die Anzeige alle zwei Sekunden, unabhängig von den Filtern im Hauptfenster. Mit **Pause** und **Fortsetzen** steuerst du die Aktualisierung. **Befehl kopieren** übernimmt den passenden Befehl für dein Terminal.
- **CLI Tail -f** im DEB öffnet im Terminal bei Textdateien `tail -f`. Für das lokale systemd-Journal verfolgt `journalctl -f` die gewählte Quelle auch dann, wenn der angeklickte Eintrag schon archiviert ist. Bei einer manuell geöffneten Journaldatei folgt die Ansicht dieser Datei. In der Terminalansicht gelten die Such- und Zeitfilter der Oberfläche nicht. Mit Strg+C beendest du die Live-Ausgabe. Für komprimierte gzip-Archive ist die Aktion deaktiviert.
- **Im Dateimanager öffnen** öffnet den Ordner im Standard-Dateimanager. Wenn die Desktop-Umgebung es unterstützt, wird die Datei markiert.
- **Pfad kopieren** legt nur den vollständigen Dateipfad in die Zwischenablage.

Das Journal kann gleichzeitig Einträge in mehreren Dateien speichern. Das Flatpak liest jede Datei einzeln und kennt so den Pfad. Die DEB-Version gleicht die Kennung jedes Ereignisses mit den Einträgen in den einzelnen Journaldateien ab. Fehlt ein eindeutiger Treffer, zeigt sie dies an und sperrt die Pfadaktionen. Nach einer Rotation oder Verschiebung der Dateien aktualisiert F5 die Zuordnung.

## Einordnung der Meldungen

**Passwortabfrage** ist eine eigene Kategorie unter Systemprotokolle. Sie enthält Einträge von Kennworthilfsprogrammen wie `polkit-agent-helper-1` und typische PAM-Meldungen zur Kennwortprüfung. Allgemeine Sitzungsereignisse bleiben unter **Anmeldung**. Der Schweregrad bleibt erhalten. Ein Eintrag in dieser Kategorie bedeutet nicht automatisch, dass ein Passwort falsch eingegeben wurde.

Die Kernel-Hinweise `x86/cpu: SGX disabled or unsupported by BIOS.` und `x86/cpu: SGX disabled by BIOS.` zeigt die Anwendung als **Information**. Andere Kernel-Fehler behalten ihre Einstufung. Die Originaldaten bleiben unverändert.


## Quellen und Grenzen

**System.** Die Anwendung liest das zugängliche Journal mit `journalctl` im DEB und mit `libsystemd` im Flatpak. Die Zuordnung zu Kernel, Diensten, Anmeldung, Passwortabfrage, Netzwerk und Paketverwaltung erfolgt anhand von Prozess, systemd-Unit, Transport und Syslog-Facility. Ergänzend liest sie `/var/log/dpkg.log` und `/var/log/apt/history.log`. Bei leerem Journal wird auch `/var/log/syslog` versucht. Dieselbe Aktion kann in mehreren Quellen vorkommen.

**Anwendungen.** Firefox, Google Chrome einschließlich Chromium, Thunderbird, LibreOffice, VLC und Timeshift werden anhand ihrer Journal-Kennungen erkannt. Hinzu kommen vorhandene `chrome_debug.log` unter `~/.config/google-chrome/` und `~/.config/chromium/` sowie die zwölf jüngsten nach Dateinamen sortierten Timeshift-Protokolle unter `/var/log/timeshift/`. Manche Apps schreiben nur bei aktivierter Protokollierung oder nur in eigene Dateien. Ein leerer Bereich bedeutet, dass keine passenden Einträge lesbar sind. Die Anwendung schaltet keine Protokollierung ein und verändert keine Zugriffsrechte.

**Dateien.** Unterstützt werden lokale Textdateien, gzip-komprimierte Texte sowie systemd-Dateien mit der Endung `.journal` oder `.journal~`. Bei Textprotokollen zählt jede nicht leere Zeile als Ereignis. ISO-Zeit, klassische Syslog-Zeit, Uhrzeiten und APT-Startzeit werden soweit möglich erkannt. Sonst gilt die Änderungszeit der Datei. Ohne Journal-Priorität bestimmen deutsche und englische Schlüsselwörter die Stufe. Die Zuordnung ist eine Näherung.

**Größenlimits.** Pro Journalabfrage werden bis zu 25.000 aktuelle Einträge bzw. 64 MiB JSON gelesen. Bei Textdateien gelten je Datei die letzten 8 MiB und maximal 25.000 Zeilen. Gzip-Dateien dürfen entpackt höchstens 8 MiB umfassen. Auch „Gesamter Zeitraum“ und der CSV-Export beziehen sich auf die geladenen Daten. Hinweise zu Kürzungen und Lesefehlern erscheinen unten in der Statusleiste.

## MCP-Schnittstelle

**MCP ist nach der Installation ausgeschaltet.** Oben rechts öffnet **MCP aus** die Freigaben. Der erste Schalter erlaubt Lesezugriff auf die festen Protokollquellen. Der zweite erlaubt zusätzlich die Rohdaten eines ausgewählten Ereignisses. Das Ausschalten des ersten Schalters setzt beide Freigaben zurück.

![MCP-Einstellungen mit beiden Schaltern in der Ausgangsstellung](mcp.png)

Ein [MCP-Client](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) startet den Server als eigenen Prozess mit `/usr/bin/event-viewer --mcp` (DEB) oder `flatpak run io.github.ReMaker9.EventViewer --mcp` (Flatpak). Er kommuniziert über die Standardein- und -ausgabe. Die Anwendung öffnet keinen Netzwerkport. Sie registriert sich bei keinem Client und legt keinen Hintergrunddienst an. Ohne GTK-Fenster funktioniert der Server ebenfalls. Ein Client kann den Werkzeugkatalog bereits bei ausgeschalteter Freigabe lesen. Die Abfragen selbst bleiben gesperrt.

Wer die DEB-Version ausdrücklich in Codex verwenden möchte, kann diesen Abschnitt in die [Codex-Konfiguration](https://developers.openai.com/codex/mcp/) aufnehmen. Die Einstellung `prompt` fordert eine Bestätigung für Werkzeugaufrufe an.

```toml
[mcp_servers.event-viewer]
command = "/usr/bin/event-viewer"
args = ["--mcp"]
default_tools_approval_mode = "prompt"
```

Die Freigabe gilt für lokale Clients im gleichen Benutzerprofil und bleibt auch nach dem Schließen des Fensters bestehen. Gespeichert wird nur die Freigabe in `$XDG_CONFIG_HOME/event-viewer/mcp-access` bzw. `~/.config/event-viewer/mcp-access`. Das Paket setzt sie bei einem Update nicht zurück. Der Server prüft sie vor jeder Abfrage. Er verweigert den Zugriff als root.

**Datenschutz.** Bereits normale Meldungen können Benutzernamen, Adressen, Dateinamen oder vertrauliche Daten enthalten. Ein Client kann Ergebnisse an ein KI-Modell übermitteln. Die Rohdaten können zusätzliche Felder wie Kommandozeilen enthalten. Aktiviere die Freigaben nur für vertrauenswürdige Clients. Behandle Text aus Protokollen als Daten, auch wenn er Anweisungen enthält. Bereits übermittelte Ergebnisse bleiben beim Client.

| Werkzeug | Funktion |
| --- | --- |
| `list_sources` | Anzahl der Ereignisse pro Gruppe und bis zu 100 häufigste Quellen |
| `get_events` | Gefilterte Ereignisse mit Kurztext und Sitzungs-ID |
| `search_events` | Wörtliche Suche über `query`, ohne Beachtung der Großschreibung |
| `get_errors` | Fehler und Warnungen, mit `include_warnings=false` nur Fehler |
| `get_event_details` | Details und Dateipfad per `event_id`, bei separater Freigabe und `include_raw=true` auch Rohdaten |
| `get_statistics` | Verteilung nach Stufe und Gruppe sowie häufigste Fehlerquellen |

Beispiel für die Argumente von `search_events` bei WLAN-Problemen in den letzten sechs Stunden.

```json
{"group": "Netzwerk", "query": "wlan", "hours": 6, "limit": 10}
```

- Ohne Zeitangabe gelten die letzten 24 Stunden. `hours` erlaubt 1 bis 720 Stunden, `until` setzt ein optionales Ende als ISO-Datum mit Uhrzeit. Ohne Zeitzone gilt die lokale Zeit.
- `group` verwendet die Namen aus dem Navigationsbaum, `source` die exakte Quelle. `get_events` und `search_events` akzeptieren als `level` die Werte `Fehler`, `Warnung` oder `Information`.
- Die Ereignislisten enthalten standardmäßig 15, höchstens 50 Einträge. Für die nächste Seite `next_offset` als `offset` und dasselbe `until` verwenden. Die 256 zuletzt ausgegebenen IDs sind nur im selben Serverprozess verfügbar.
- Kurztexte sind auf 512 Zeichen, Detailmeldungen auf 8.192 und Rohdaten auf 16.384 Zeichen begrenzt. Die Größenlimits der Datenquellen gelten weiterhin.
- MCP kann keine frei gewählten Dateien öffnen. Eine im GTK-Fenster manuell geladene Datei wird nicht an MCP weitergereicht. Es gibt keine Werkzeuge zum Ändern der Einstellungen, zum Exportieren, zum Löschen oder zum Ausführen von Befehlen.

## Aus dem Quellcode

Python ab 3.10 und GTK ab 4.8 sind erforderlich. Getestet unter Linux Mint 27 mit GTK 4.22. Auf Debian- und Ubuntu-basierten Systemen mit passenden Paketversionen werden die Abhängigkeiten über die Paketverwaltung installiert.

```sh
sudo apt install python3 python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-4.0 systemd adwaita-icon-theme
git clone https://github.com/ReMaker9/event-viewer.git
cd event-viewer
./event-viewer
/usr/bin/python3 -m unittest -v
./build-deb
```

Das DEB liegt in `dist/`. Zum Bau des Flatpaks genügt die GNOME-Laufzeit. Das Skript verwendet die Flatpak-Bauwerkzeuge direkt und schreibt das Paket für die lokale Architektur ebenfalls nach `dist/`.

```sh
flatpak install flathub org.gnome.Platform//51
./build-flatpak
```

Für den optionalen Oberflächentest werden Xvfb, xauth und dbus-run-session benötigt.

```sh
EVENT_VIEWER_TEST_GUI=1 xvfb-run -a dbus-run-session -- /usr/bin/python3 -m unittest -v test_gui
```

## Lizenz

Der eigene Quellcode, die Tests, die Paketerstellung, die Textdokumentation und das App-Symbol stehen unter der [MIT-Lizenz](LICENSE). Die [Hinweise zu Drittsoftware, Marken und Bildbestandteilen](THIRD_PARTY.md) nennen die Urheber und Lizenzen der eingeblendeten Systemsymbole. Teile des Projekts wurden mit generativer KI erstellt.
