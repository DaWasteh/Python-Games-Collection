# 🎮 Psykanoid

Psykanoid ist ein schnelles Neon-Breakout für **einen oder zwei lokale Spieler**. Es benötigt außer Pygame keine Spiel-Assets: Grafik und Sound werden zur Laufzeit erzeugt.

## Highlights

- **Solo-Run und lokales Neon-Duell**
- Zwei getrennte Bälle und Leben im Duell; Treffer können weiterhin Punkte „stehlen“
- Präzise Kreis-gegen-Rechteck-Kollisionen ohne falsche Ecktreffer
- Normale, verstärkte und gepanzerte Steine mit sichtbarem Schadenszustand
- Sechs Level-Layouts mit Einflug-Animation, danach mit wachsendem Panzeranteil
- Combo-Bonus für Serien ohne Paddle-Kontakt mit steigender Tonhöhe
- Neon-Optik mit additiven Glows, Synthwave-Boden, Schockwellen, Splittern, Screen-Shake und Punkte-Popups
- Game-Over-Statistik pro Spieler und Sitzungsrekord
- Fortlaufende Level, steigendes Balltempo und Level-Bonus
- Maus-, Tastatur- und Fullscreen-Bedienung
- Automatische Pause bei Fokusverlust
- Synthetische Sounds **ohne NumPy und ohne externe Audiodateien**
- Gecachte Grafikeffekte, begrenzte Partikelzahl und 30-FPS-Limit in ruhenden Menüs

## Steuerung

### Menü

| Aktion | Taste |
|---|---|
| Modus wählen | `←` / `→` oder `1` / `2` |
| Spiel starten | `Enter` oder `Leertaste` |
| Vollbild | `F11` oder `Alt` + `Enter` |
| Ton an/aus | `M` |
| Beenden | `Esc` |

Alle großen Menüflächen lassen sich auch anklicken.

### Im Spiel

| Aktion | Spieler 1 / Solo | Spieler 2 |
|---|---|---|
| Bewegen | `A` / `D` | `←` / `→` |
| Eigenen Ball starten | `W` (Solo zusätzlich `Leertaste`) | `O` |
| Pause | `P` oder `Esc` | `P` oder `Esc` |
| Ton an/aus | `M` | `M` |
| Vollbild | `F11` oder `Alt` + `Enter` | `F11` oder `Alt` + `Enter` |

Im Pause-Menü: `P`/`Esc` fortsetzen, `R` neu starten, `Q` zum Hauptmenü.

## Spielregeln

- Ein zerstörter Stein bringt **100 Punkte**, jeder Treffer auf einen noch stehenden verstärkten oder gepanzerten Stein **20 Punkte**.
- Jeder weitere zerstörte Stein ohne Paddle-Kontakt erhöht die Combo und bringt **25 Bonuspunkte** mehr (höchstens +200).
- Ein verfehlter eigener Ball kostet ein Leben und bis zu **50 Punkte**.
- Im Duell bestimmt der letzte Paddle-Treffer, wer die nächsten Steinpunkte erhält. Das Leben bleibt korrekt dem ursprünglichen Ballbesitzer zugeordnet.
- Sind alle Steine zerstört, startet das nächste Level. Jeder noch aktive Spieler erhält **500 Bonuspunkte**.
- Das Balltempo steigt in den ersten Leveln leicht an.
- Solo endet nach dem letzten Leben; im Duell erst, wenn beide Spieler ausgeschieden sind.

## Installation und Start

Unterstützt wird Python **3.10 bis 3.14** (ab 3.14 automatisch mit `pygame-ce`).

```bash
git clone https://github.com/DaWasteh/Python-Games-Collection.git
cd Python-Games-Collection
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe psykanoid\psykanoid.py
```

Alternativ über den gemeinsamen Launcher:

```bash
.venv\Scripts\python.exe launcher.py
```

## Tests

Die Regressionstests laufen ohne sichtbares Fenster und benötigen kein Audiogerät:

```bash
set SDL_VIDEODRIVER=dummy
set SDL_AUDIODRIVER=dummy
python -m unittest discover -s psykanoid/tests -p "test_*.py" -v
```

Geprüft werden unter anderem Start und Rendering aller Ansichten, Paddle-Grenzen, Ball-/Lebenszuordnung, echte Kreiskollisionen, Tunneling bei hohem Tempo, Mindest-Abprallwinkel, Paddle-Seitenkontakte, Level-Layouts, Brick-Reaktion, Launch-Verhalten, Game-Over-Eingabesperre, Pause/Reset und das Audioformat.

## Technik

- Python 3.10–3.14
- Pygame 2.6+ bzw. pygame-ce 2.5+ (Python 3.14)
- Logische Auflösung: 1024 × 768, skalierbares Fenster mit Fallback
- Gameplay: feste 60-Hz-Simulation
- Menüs/Pause: ressourcenschonende 30 FPS
- Version: **1.2.0**

## Standalone-EXE

Ein reproduzierbarer Windows-Build kann mit PyInstaller erzeugt werden:

```bash
python -m pip install -r requirements-build.txt
python -m PyInstaller --onefile --windowed --name Psykanoid psykanoid/psykanoid.py
```

Die Ausgabe liegt anschließend unter `dist/Psykanoid.exe`.

## Lizenz

Die Lizenzierung gilt projektweit und wird in der Root-Dokumentation angegeben.
