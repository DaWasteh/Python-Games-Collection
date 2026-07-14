# 🐍🎮 Python Games Collection

[![CI](https://github.com/DaWasteh/Python-Games-Collection/actions/workflows/ci.yml/badge.svg)](https://github.com/DaWasteh/Python-Games-Collection/actions/workflows/ci.yml)

Eine Sammlung von Python/Pygame-Spielen mit gemeinsamem Launcher-Menü:
Launcher starten, Spiel auswählen, spielen – nach dem Beenden landet man
wieder im Menü.

## 🎮 Die Spiele

| Spiel | Ordner | Beschreibung |
|---|---|---|
| 🧱 **Psykanoid** | [`psykanoid/`](psykanoid/) | Breakout mit Singleplayer- und kompetitivem 2-Spieler-Modus |
| 🚜 **PyTank** | [`pytank/`](pytank/) | 2D-Tank-Arena mit FFA, Horde & Missionen, Co-op und State-Machine-KI |

Jeder Spiel-Ordner enthält ein eigenes README mit Details, Steuerung und Features.

## 🚀 Starten

Voraussetzung: Python ≥ 3.10

```bash
git clone https://github.com/DaWasteh/Python-Games-Collection.git
cd Python-Games-Collection
pip install -r requirements.txt
python launcher.py
```

**Steuerung im Menü:** ↑/↓ (oder W/S) wählen · Enter oder Mausklick starten · Esc beenden

Einzelne Spiele lassen sich auch direkt starten:

```bash
python psykanoid/psykanoid.py
python pytank/pytank.py
```

💡 Für Windows liegt in jedem Spiel-Ordner unter `dist/` zusätzlich eine
fertige `.exe`, die ohne Python-Installation läuft.

## 📜 Historie

Dieses Repository fasst die ehemals eigenständigen Repositories
**Psykanoid** und **PyTank** zusammen. Die vollständige Commit-Historie
beider Spiele wurde per `git subtree` übernommen.
