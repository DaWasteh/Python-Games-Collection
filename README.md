# 🐍🎮 Python Games Collection

[![CI](https://github.com/DaWasteh/Python-Games-Collection/actions/workflows/ci.yml/badge.svg)](https://github.com/DaWasteh/Python-Games-Collection/actions/workflows/ci.yml)

Zwei vollständig lokale Pygame-Spiele mit einem gemeinsamen, übersichtlichen Launcher. Beide Spiele erzeugen Grafik und Audio selbst; zusätzliche Asset-Downloads sind nicht nötig.

## Spiele

| Spiel | Beschreibung | Details |
|---|---|---|
| **Psykanoid** | Modernes Neon-Breakout für einen oder zwei lokale Spieler | [README](psykanoid/README.md) |
| **PyTank** | Große Tank-Arena mit FFA, Horde, Story-Missionen und optionalem Co-op | [README](pytank/README.md) |

## Voraussetzungen

- Python **3.10 bis 3.14** (ab 3.14 automatisch mit dem API-kompatiblen `pygame-ce`)
- Windows, Linux oder macOS mit funktionierender Pygame-Anzeige
- Für die Windows-EXE-Builds: Python 3.12 und PyInstaller

Die CI validiert jede Änderung unter Python 3.10, 3.11, 3.12, 3.13 und 3.14. Für Python 3.14 gibt es kein Wheel von Pygame 2.6.1; `requirements.txt` installiert dort per Environment-Marker automatisch `pygame-ce`, das dieselbe `import pygame`-API bereitstellt.

## Installation

```bash
git clone https://github.com/DaWasteh/Python-Games-Collection.git
cd Python-Games-Collection
python -m venv .venv
```

Windows:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe launcher.py
```

Linux/macOS:

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python launcher.py
```

Im Launcher wählt man mit `↑`/`↓` oder `W`/`S`; `Enter`, `Leertaste`, Klick oder Touch startet. `Esc` beziehungsweise `Q` beendet den Launcher. Nach Ende eines Spiels erscheint das Launcher-Menü wieder.

Die registrierten Spiele lassen sich ohne GUI prüfen:

```bash
python launcher.py --list
```

Der Befehl liefert einen Fehlercode, falls ein Spielskript fehlt.

## Direkter Start

```bash
python psykanoid/psykanoid.py
python pytank/pytank.py
```

Beide Spiele unterstützen skalierte Fenster, Vollbild, Maus-Menüs, synthetisches Audio und automatische Pause bei Fokusverlust; PyTank bietet zusätzlich Touch-Menüs.

## Entwicklung und Tests

Entwicklungswerkzeuge installieren:

```bash
python -m pip install -r requirements-dev.txt
```

Alle lokalen Prüfungen:

```bash
python -m py_compile launcher.py psykanoid/psykanoid.py pytank/pytank.py
python launcher.py --list
ruff check .
ruff format --check .
python -m flake8 .
python -m unittest discover -s tests -v
python -m unittest discover -s psykanoid/tests -v
python -m unittest discover -s pytank/tests -v
```

Für Headless-Systeme:

```bash
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy python -m unittest discover -s pytank/tests -v
```

Unter Windows können die Variablen in PowerShell mit `$env:SDL_VIDEODRIVER="dummy"` und `$env:SDL_AUDIODRIVER="dummy"` gesetzt werden.

Die Regressionstests decken unter anderem Kollisionen (inklusive Tunneling bei hohem Balltempo), Mehrspieler-Lebenszyklen, Co-op-Eliminierung, Kartenkonnektivität, KI-Patrouillen, Spawn-Abstände, Audioformat und Sound-Cache, Mute-Wiederherstellung, Ressourcenlimits, Headless-Rendering sowie Doppelstart-Schutz und Exitcodes des Launchers ab.

## Windows-Builds

```bash
python -m pip install -r requirements-build.txt
pyinstaller --noconfirm --clean --onefile --windowed --name Psykanoid --distpath psykanoid/dist --workpath build/psykanoid --specpath build/specs psykanoid/psykanoid.py
pyinstaller --noconfirm --clean --onefile --windowed --name PyTank --distpath pytank/dist --workpath build/pytank --specpath build/specs pytank/pytank.py
```

Bei einem `v*`-Tag erstellt die GitHub-Actions-Pipeline beide Windows-EXEs, startet sie fünf Sekunden lang mit SDL-Dummy-Treibern und veröffentlicht sie als Workflow-Artefakt.

## Projektstruktur

```text
.
├── launcher.py
├── requirements.txt
├── requirements-dev.txt
├── requirements-build.txt
├── ruff.toml
├── tests/                  # Launcher-Tests
├── psykanoid/
│   ├── psykanoid.py
│   ├── README.md
│   └── tests/
└── pytank/
    ├── pytank.py
    ├── README.md
    └── tests/
```

## Version

Aktueller Release-Stand: **1.2.0** (`v1.2`). Details stehen im [Changelog](CHANGELOG.md).

## Lizenz

Dieses Projekt steht unter der [MIT-Lizenz](LICENSE).

## Historie

Dieses Repository vereint die früher eigenständigen Repositories **Psykanoid** und **PyTank**. Ihre Commit-Historien wurden per `git subtree` übernommen.
