# 🚜 PyTank - Tank Battle Arena

PyTank ist eine große lokale 2D-Tank-Arena in Python/Pygame. Das Spiel kombiniert drei Modi, optionale Zwei-Spieler-Teams, taktische Karten, State-Machine-KI, Powerups und vollständig synthetisiertes Stereo-Audio.

## Highlights

- **Free For All:** solo jeder gegen jeden; im Co-op treten feste Zweierteams gegeneinander an
- **Horde:** zehn Wellen mit fair angekündigten Spawnpunkten und finaler Bosswelle
- **Missionen:** drei kurze Tutorial-/Story-Einsätze mit eigenen Karten und Briefings
- **Co-op-Add-on:** in jedem Modus aktivierbar; das Match endet erst, wenn beide Spieler ausgeschieden sind
- **Vier KI-Stufen:** Leicht, Mittel, Schwer und Mixed
- **Elf verbundene Karten:** acht Arenen und drei Missionskarten
- **Powerups:** Shield, Double Shot und Repair
- **Präzise Bewegung:** Subpixel-Reste bleiben auch bei langsamen Gegnern und diagonalen Projektilen erhalten
- **Moderne Oberfläche:** skalierbares Fenster, Fullscreen-Fallback, Maus, Touch, Tastaturfokus und gut lesbares HUD
- **Neue Grafik (1.2):** rotierte Panzer mit animierten Ketten, Pseudo-3D-Wände mit Schattenwurf, Kettenspuren, Brandflecken und Schutt, Mündungsfeuer, Explosionen mit Licht und Druckwelle
- **Mitdenkendes HUD:** Panels werden transparent, sobald ein Panzer darunter fährt; Wellen-Ansagen und Endscreens mit Statistik
- **Ressourcenschonend:** feste 60-Hz-Simulation, 30 FPS in ruhenden Zuständen, Font-/Text-/Panel-/Partikel-Caches und harte Entity-Limits
- **Kein Asset-Ordner nötig:** Sounds, Texturen und Effekte entstehen zur Laufzeit

## Spielmodi

### Free For All

- **Solo:** ein Spieler und sieben KI-Panzer; jeder Tank ist ein eigenes Team.
- **Co-op:** zwei Spieler bilden ein Team, die sechs KI-Panzer werden ebenfalls paarweise gruppiert.
- Gewonnen hat das letzte aktive Team.

### Horde

- Solo oder lokal zu zweit.
- Gegner erscheinen erst nach einem sichtbaren Warnmarker.
- Die Basis besitzt fünf Trefferpunkte und wird nach jeder Welle teilweise repariert.
- Kein Zeitlimit: Die zehn Wellen sind die Uhr.
- Die Anzahl gleichzeitig aktiver Gegner ist begrenzt; spätere Wellen werden anspruchsvoller.

### Missionen

1. **Die letzte Hoffnung** - Tutorial / super leicht
2. **Der Rostpass** - leicht
3. **Ferrum-Brücke** - mittel

Während eines Briefings ist die Simulation eingefroren. `Enter`, Leertaste, Klick oder Touch schließt den Text sofort.

## Steuerung

### Menüs

| Aktion | Taste / Eingabe |
|---|---|
| Modus oder Karte wählen | Pfeiltasten, `W`/`S`/`A` oder Zifferntasten |
| Bestätigen / starten | `Enter`, Leertaste, Klick oder Touch |
| Co-op umschalten | `C` |
| KI-Schwierigkeit wechseln | `D` |
| Zurück | `Esc` oder Backspace |
| Vollbild | `F`, `F11` oder `Alt` + `Enter` |
| Ton stummschalten | `M` |

### Spieler 1

| Aktion | Taste |
|---|---|
| Bewegen | `WASD` |
| Schießen | Leertaste |

### Spieler 2

| Aktion | Taste |
|---|---|
| Bewegen | Pfeiltasten |
| Schießen | `Enter` |

### Während des Spiels

| Aktion | Taste |
|---|---|
| Pause / fortsetzen | `Esc` oder `P` |
| Musik leiser / lauter | `V` / `C` |
| Effekte leiser / lauter | `B` / `N` |
| Vorherige Lautstärken stummschalten / wiederherstellen | `M` |
| Vollbild | `F11` oder `Alt` + `Enter` (`F` nur in Menüs, weil es neben `D` liegt) |

Nach einem Lebensverlust ist der Panzer eine halbe Sekunde eingefroren und danach 2,5 Sekunden unverwundbar beweglich. Sieg- und Game-Over-Screen ignorieren die Feuertasten in den ersten Momenten, damit das Ergebnis sichtbar bleibt.

Im Pausemenü setzt `Esc`/`P` fort, `R` startet die Runde neu und `Q` kehrt zum Hauptmenü zurück. Die beiden Audioregler unten rechts reagieren auch auf Maus und Touch. Bei Fokusverlust pausiert das Spiel automatisch.

## Installation

Unterstützt und in CI geprüft: Python **3.10 bis 3.14**. Bis 3.13 wird Pygame 2.6.1 (2.x-Reihe) verwendet, ab 3.14 automatisch das API-kompatible `pygame-ce`.

Vom Root-Verzeichnis der Collection:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe pytank\pytank.py
```

Oder über den gemeinsamen Launcher:

```powershell
.venv\Scripts\python.exe launcher.py
```

## Tests und Qualität

```bash
python -m pip install -r requirements-dev.txt
python -m py_compile pytank/pytank.py
ruff check .
ruff format --check .
python -m flake8 .
python -m unittest discover -s pytank/tests -v
```

Headless unter Linux/macOS:

```bash
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy python -m unittest discover -s pytank/tests -v
```

Über 40 PyTank-Regressionstests prüfen unter anderem:

- Start und Rendering aller Ansichten
- stabile Font-/Text-Caches
- alle Karten, Schlüsselflächen und Konnektivität
- deterministische Seeds ohne Veränderung des Gameplay-Zufalls
- Horde-Telegraphen und Wellenwechsel
- Subpixel-Bewegung, Tankblocker und rein visuellen Screen-Shake
- Co-op-Eliminierung und Friendly Fire
- Briefing-Pause und Partikellimit
- echtes 16-Bit-Stereoformat, Mixerkanäle, LRU-Cache und exakte Mute-Wiederherstellung
- keine Neusynthese bei Lautstärkeänderungen
- KI-Wegpunkte außerhalb von Wänden und Auflösen blockierter Patrouillen
- Respawn-Schutz, Endscreen-Eingabesperre, Missions-Startabstand und letzter Wellenbonus
- Effekt-, Popup- und Decal-Limits

## Windows-EXE

Vom Root-Verzeichnis:

```bash
python -m pip install -r requirements-build.txt
pyinstaller --noconfirm --clean --onefile --windowed --name PyTank --distpath pytank/dist --workpath build/pytank --specpath build/specs pytank/pytank.py
```

Die Ausgabe liegt unter `pytank/dist/PyTank.exe`. Getaggte Releases werden zusätzlich in GitHub Actions gebaut und fünf Sekunden lang headless gestartet.

## Technische Eckdaten

- Logische Auflösung: **1600 × 1200**, automatisch skaliert
- Simulation: feste **60 Hz** mit begrenztem Aufholbudget
- Menüs, Pause und Endansichten: **30 FPS**
- Mixer: 16-Bit, 48 kHz, Stereo; 24 Playback-Kanäle
- Version: **1.2.0**

## Lizenz

Die Lizenzierung gilt projektweit und wird im Repository-Root angegeben.
